"""CLI entrypoint for fgo-maa (M0 diagnostics & future task runner)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np
from maa.define import MaaMacOSInputMethodEnum, MaaMacOSPermissionEnum
from maa.library import Library
from maa.toolkit import Toolkit

from fgo_maa.controllers import (
    ControllerMode,
    PlayToolsClient,
    PlayToolsError,
    analyze_frame,
    create_controller,
    discover_playcover_windows,
    select_fgo_window,
)


def _save_and_report_frame(label: str, image: np.ndarray, output_dir: Path) -> None:
    report = analyze_frame(image)
    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = output_dir / f"{label}.png"
    cv2.imwrite(str(out_path), image)
    status = "WARN(blank/grey)" if report.is_suspicious_blank else "OK"
    ratio_flag = "16:9" if report.is_16_9 else f"NON-16:9 ({report.aspect_ratio:.3f})"
    print(
        f"  [{label}] {status} | {report.width}x{report.height} ({ratio_flag}) | "
        f"mean={report.mean_brightness:.1f} std={report.std_dev:.1f} -> {out_path}"
    )


def _cmd_probe(args: argparse.Namespace) -> int:
    print(f"MaaFramework version: {Library.version()}")

    screen_perm = Toolkit.macos_check_permission(MaaMacOSPermissionEnum.ScreenCapture)
    access_perm = Toolkit.macos_check_permission(MaaMacOSPermissionEnum.Accessibility)
    print(f"macOS ScreenCapture permission : {screen_perm}")
    print(f"macOS Accessibility permission : {access_perm}")

    if args.request_permissions:
        if not screen_perm:
            Toolkit.macos_request_permission(MaaMacOSPermissionEnum.ScreenCapture)
            Toolkit.macos_reveal_permission_settings(MaaMacOSPermissionEnum.ScreenCapture)
        if not access_perm:
            Toolkit.macos_request_permission(MaaMacOSPermissionEnum.Accessibility)

    window_id: int | None = args.window_id
    address: str | None = args.address
    bundle_id: str = args.uuid or ""

    if screen_perm:
        targets = discover_playcover_windows()
        print(f"Discovered desktop windows     : {len(targets)}")
        picked = select_fgo_window(targets, keyword=args.window_keyword)
        if picked is not None:
            print(
                f"Auto-matched window            : id={picked.window_id} "
                f"bundle={picked.bundle_id!r} title={picked.window_title!r} "
                f"playtools={picked.playtools_address!r}"
            )
            window_id = window_id if window_id is not None else picked.window_id
            address = address or picked.playtools_address
            bundle_id = bundle_id or picked.bundle_id
        else:
            print("Auto-matched window            : None (FGO not running or keyword mismatch)")
    else:
        print(
            "Note: ScreenCapture permission not granted for this host app; "
            "skipping desktop window auto-discovery and ScreenCaptureKit channels."
        )

    output_dir = Path(args.output_dir)
    include_contact = args.touch_protocol == "6byte"
    modes_to_test = (
        ["playtools", "playcover", "hybrid", "macos"] if args.mode == "all" else [args.mode]
    )

    if address:
        print(f"\n--- Probing MaaTools TCP ({address}) ---")
        client = PlayToolsClient(address, include_contact_byte=include_contact)
        try:
            client.connect()
            print(f"  Connected | version={client.version} | size={client.screen_size}")
            try:
                queried_bundle = client.get_bundle_id()
                if queried_bundle:
                    bundle_id = bundle_id or queried_bundle
                print(f"  Bundle ID : {queried_bundle}")
            except (OSError, PlayToolsError) as exc:
                print(f"  Bundle ID : FAILED ({exc})")

            if client.version >= 3:
                try:
                    rect = client.get_rect()
                    print(
                        f"  WindowRect: win=({rect.win_x},{rect.win_y},{rect.win_width}x"
                        f"{rect.win_height}) content=({rect.content_width}x{rect.content_height}) "
                        f"titlebar={rect.titlebar_height}"
                    )
                except (OSError, PlayToolsError) as exc:
                    print(f"  WindowRect: FAILED ({exc})")

            if "playtools" in modes_to_test:
                try:
                    _save_and_report_frame("playtools_scrn", client.screencap_rgba(), output_dir)
                except (OSError, PlayToolsError) as exc:
                    print(f"  [playtools_scrn] FAILED: {exc}")
                if client.version >= 3:
                    try:
                        _save_and_report_frame("playtools_bgr", client.screencap_bgr(), output_dir)
                    except (OSError, PlayToolsError) as exc:
                        print(f"  [playtools_bgr] FAILED: {exc}")

            if args.test_tap is not None:
                tx, ty = args.test_tap
                print(
                    f"  Sending test tap ({tx}, {ty}) via PlayTools ({args.touch_protocol})..."
                )
                client.click(tx, ty)
                print("  Test tap sent.")
        except (OSError, PlayToolsError) as exc:
            print(f"  PlayTools TCP connection FAILED: {exc}")
        finally:
            client.close()
    else:
        print("\nNo PlayTools address supplied or discovered (pass --address localhost:<port>).")

    if "playcover" in modes_to_test and address:
        print("\n--- Probing MaaFramework PlayCoverController ---")
        try:
            ctrl = create_controller(
                ControllerMode.PLAYCOVER,
                playtools_address=address,
                uuid=bundle_id,
            )
            if not ctrl.post_connection().wait().succeeded:
                print("  [playcover] connection FAILED")
            elif not ctrl.post_screencap().wait().succeeded:
                print("  [playcover] screencap FAILED")
            else:
                _save_and_report_frame("maafw_playcover", ctrl.cached_image, output_dir)
        except Exception as exc:
            print(f"  [playcover] ERROR: {exc}")

    if "hybrid" in modes_to_test and address and window_id is not None and screen_perm:
        print("\n--- Probing HybridPlayCoverController (SCK + MaaTools touch) ---")
        try:
            ctrl = create_controller(
                ControllerMode.HYBRID,
                playtools_address=address,
                window_id=window_id,
                uuid=bundle_id,
                include_contact_byte=include_contact,
            )
            if not ctrl.post_connection().wait().succeeded:
                print("  [hybrid] connection FAILED")
            elif not ctrl.post_screencap().wait().succeeded:
                print("  [hybrid] screencap FAILED")
            else:
                _save_and_report_frame("maafw_hybrid", ctrl.cached_image, output_dir)
        except Exception as exc:
            print(f"  [hybrid] ERROR: {exc}")

    if "macos" in modes_to_test and window_id is not None and screen_perm:
        print("\n--- Probing MaaFramework MacOSController (SCK + PostToPid) ---")
        try:
            ctrl = create_controller(
                ControllerMode.MACOS,
                window_id=window_id,
                macos_input_method=MaaMacOSInputMethodEnum.PostToPid,
            )
            if not ctrl.post_connection().wait().succeeded:
                print("  [macos] connection FAILED")
            elif not ctrl.post_screencap().wait().succeeded:
                print("  [macos] screencap FAILED")
            else:
                _save_and_report_frame("maafw_macos", ctrl.cached_image, output_dir)
        except Exception as exc:
            print(f"  [macos] ERROR: {exc}")

    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fgo-maa",
        description="FGO automation tool on Apple Silicon Mac (PlayCover) powered by MaaFramework",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    probe = subparsers.add_parser(
        "probe",
        help="Smoke-test PlayCover / macOS controllers, permissions, resolution, and screencap",
    )
    probe.add_argument(
        "--mode",
        choices=["all", "playtools", "playcover", "hybrid", "macos"],
        default="all",
        help="Which controller channel(s) to probe (default: all)",
    )
    probe.add_argument("--address", help="PlayTools TCP address, e.g. localhost:54321")
    probe.add_argument("--window-id", type=int, help="macOS CGWindowID override")
    probe.add_argument("--uuid", help="Target iOS app bundle identifier override")
    probe.add_argument("--window-keyword", help="Substring to match target window title/bundle")
    probe.add_argument(
        "--touch-protocol",
        choices=["6byte", "5byte"],
        default="6byte",
        help="PlayTools TUCH payload variant: 6byte (MaaFramework) or 5byte (legacy MAA)",
    )
    probe.add_argument(
        "--test-tap",
        nargs=2,
        type=int,
        metavar=("X", "Y"),
        help="Optional safe tap coordinates (in MaaTools SIZE space) to verify touch input",
    )
    probe.add_argument(
        "--output-dir",
        default="debug/m0_probe",
        help="Directory to save diagnostic PNG frames (default: debug/m0_probe)",
    )
    probe.add_argument(
        "--request-permissions",
        action="store_true",
        help="Request missing macOS ScreenCapture / Accessibility permissions",
    )
    probe.set_defaults(func=_cmd_probe)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
