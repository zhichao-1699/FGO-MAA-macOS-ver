"""Optional Apple Vision OCR behind a controller-independent protocol."""

import json
import logging
import subprocess
import sys
import tempfile
import threading
import weakref
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class OcrBox:
    text: str
    x: int
    y: int
    w: int
    h: int
    confidence: float = 1.0


class OcrEngine(Protocol):
    def recognize(self, image_bgr: np.ndarray) -> tuple[OcrBox, ...]: ...


_VISION_SOURCE = r"""
#import <Foundation/Foundation.h>
#import <Vision/Vision.h>
int main(int argc, const char *argv[]) {
    @autoreleasepool {
        if (argc != 2) return 2;
        NSURL *url = [NSURL fileURLWithPath:[NSString stringWithUTF8String:argv[1]]];
        VNRecognizeTextRequest *request = [[VNRecognizeTextRequest alloc] init];
        request.recognitionLevel = VNRequestTextRecognitionLevelAccurate;
        request.recognitionLanguages = @[@"zh-Hans", @"en-US"];
        request.usesLanguageCorrection = NO;
        VNImageRequestHandler *handler = [[VNImageRequestHandler alloc]
            initWithURL:url options:@{}];
        NSError *error = nil;
        if (![handler performRequests:@[request] error:&error]) {
            fprintf(stderr, "%s", error.localizedDescription.UTF8String);
            return 3;
        }
        NSMutableArray *boxes = [NSMutableArray array];
        for (VNRecognizedTextObservation *observation in request.results) {
            VNRecognizedText *text = [[observation topCandidates:1] firstObject];
            if (!text) continue;
            CGRect r = observation.boundingBox;
            [boxes addObject:@{@"text":text.string, @"confidence":@(text.confidence),
                @"x":@(r.origin.x), @"y":@(r.origin.y),
                @"w":@(r.size.width), @"h":@(r.size.height)}];
        }
        NSData *json = [NSJSONSerialization dataWithJSONObject:boxes options:0 error:&error];
        if (!json) return 4;
        fwrite(json.bytes, 1, json.length, stdout);
    }
    return 0;
}
"""


class AppleVisionOcrEngine:
    """Compile once per instance on first use; failures leave OCR optional.

    Private temporary paths avoid shared-cache executable races. Calls are serialized
    so concurrent recognitions cannot read partially compiled helpers.
    """

    def __init__(self) -> None:
        self._directory: tempfile.TemporaryDirectory | None = None
        self._binary: Path | None = None
        self._unavailable = False
        self._lock = threading.Lock()

    def _compile(self) -> Path:
        if self._binary is None:
            self._directory = tempfile.TemporaryDirectory(prefix="fgo-vision-")
            weakref.finalize(self, self._directory.cleanup)
            directory = Path(self._directory.name)
            source = directory / "ocr.m"
            source.write_text(_VISION_SOURCE, encoding="utf-8")
            binary = directory / "ocr"
            subprocess.run(
                [
                    "clang",
                    "-fobjc-arc",
                    "-framework",
                    "Foundation",
                    "-framework",
                    "Vision",
                    str(source),
                    "-o",
                    str(binary),
                ],
                capture_output=True,
                check=True,
                timeout=60,
            )
            self._binary = binary
        return self._binary

    def recognize(self, image_bgr: np.ndarray) -> tuple[OcrBox, ...]:
        with self._lock:
            if self._unavailable:
                return ()
            if sys.platform != "darwin":
                self._unavailable = True
                logger.warning("Apple Vision OCR is unavailable on this platform")
                return ()
            try:
                binary = self._compile()
                height, width = image_bgr.shape[:2]
                with tempfile.NamedTemporaryFile(suffix=".png") as png:
                    if not cv2.imwrite(png.name, image_bgr):
                        raise ValueError("could not encode OCR image")
                    result = subprocess.run(
                        [str(binary), png.name],
                        capture_output=True,
                        text=True,
                        check=True,
                        timeout=30,
                    )
                boxes = []
                for box in json.loads(result.stdout):
                    left = max(0, min(width, round(box["x"] * width)))
                    top = max(0, min(height, round((1 - box["y"] - box["h"]) * height)))
                    right = max(left, min(width, round((box["x"] + box["w"]) * width)))
                    bottom = max(top, min(height, round((1 - box["y"]) * height)))
                    boxes.append(
                        OcrBox(
                            box["text"],
                            left,
                            top,
                            right - left,
                            bottom - top,
                            float(box["confidence"]),
                        )
                    )
                return tuple(boxes)
            except (
                OSError,
                subprocess.SubprocessError,
                ValueError,
                TypeError,
                KeyError,
                cv2.error,
            ) as exc:
                logger.warning("Apple Vision OCR failed: %s", exc)
                if self._binary is None:
                    self._unavailable = True
                return ()
