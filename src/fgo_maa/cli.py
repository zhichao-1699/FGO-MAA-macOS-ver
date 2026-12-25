"""CLI entrypoint for fgo-maa (M0 probe + M1 capture/crop/run)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import yaml
from maa.define import MaaMacOSInputMethodEnum, MaaMacOSPermissionEnum
from maa.library import Library
from maa.toolkit import Toolkit
from pydantic import ValidationError

from fgo_maa.controllers import (
    ControllerMode,
    LaunchConfig,
    PlayToolsClient,
    PlayToolsError,
    advance_boot_to_home,
    analyze_frame,
    create_controller,
    discover_playcover_windows,
    launch_playcover_app,
    select_fgo_window,
    wait_for_fgo_window,
)
from fgo_maa.domain.game_data import GameDataCatalog, expand_servant_display_names
from fgo_maa.domain.plan import BattlePlan, PlanParseError
from fgo_maa.domain.refill_policy import AppleKind, RefillPolicy
from fgo_maa.domain.support_policy import (
    GrandBondCeEffect,
    MlbFilterMode,
    SupportClass,
    SupportFallbackMode,
    SupportPolicy,
    SupportSelectionMode,
)
from fgo_maa.engine import (
    FgoRunner,
    RunnerConfig,
    TelemetryStore,
    connect_live_controller,
    crop_template_image,
    default_resource_dirs,
    load_resource_stack,
)
from fgo_maa.engine.runner import capture_frame
from fgo_maa.hooks import (
    AnomalyGuardConfig,
    BondGuardConfig,
    DropStopConfig,
    DropStopTarget,
    StuckWatchdogConfig,
    ToggleMode,
)
from fgo_maa.importers import (
    import_chaldea_config,
    import_chaldea_share_url,
    import_fga_config,
    is_chaldea_format,
    is_chaldea_share_url,
    load_plan_yaml,
    parse_fga_command,
)
from fgo_maa.tasks import (
    DailyQueueConfig,
    DailyQueuePlanner,
    LotteryConfig,
    LotteryTaskPlugin,
    SkillUpgradeConfig,
    SkillUpgradeTaskPlugin,
    create_default_task_registry,
    parse_skill_target_spec_string,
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


def _next_fixture_path(fixtures_root: Path, scene: str) -> Path:
    scene_dir = fixtures_root / scene
    scene_dir.mkdir(parents=True, exist_ok=True)
    idx = 1
    while True:
        candidate = scene_dir / f"{scene}_{idx:02d}.png"
        if not candidate.exists():
            return candidate
        idx += 1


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


def _cmd_capture(args: argparse.Namespace) -> int:
    mode = ControllerMode(args.mode)
    ctrl, picked = connect_live_controller(
        mode=mode,
        playtools_address=args.address,
        window_id=args.window_id,
        window_keyword=args.window_keyword,
    )
    image, report = capture_frame(ctrl)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
    else:
        out_path = _next_fixture_path(Path(args.fixtures_dir), args.scene)

    if not cv2.imwrite(str(out_path), image):
        print(f"ERROR: failed to write screenshot to {out_path}", file=sys.stderr)
        return 1

    status = "WARN(blank/grey)" if report.is_suspicious_blank else "OK"
    ratio_flag = "16:9" if report.is_16_9 else f"NON-16:9 ({report.aspect_ratio:.3f})"
    title = picked.window_title if picked else args.address or str(args.window_id)
    print(
        f"Captured [{status}] {report.width}x{report.height} ({ratio_flag}) "
        f"from {title!r} -> {out_path}"
    )
    return 2 if report.is_suspicious_blank else 0


def _cmd_crop(args: argparse.Namespace) -> int:
    w, h = crop_template_image(
        src_path=Path(args.source),
        x=args.x,
        y=args.y,
        width=args.width,
        height=args.height,
        dst_path=Path(args.dest),
    )
    print(f"Cropped {w}x{h} template -> {args.dest}")
    return 0


def _try_load_default_catalog(project_root: Path | None = None) -> GameDataCatalog | None:
    root = (project_root or Path(".")).resolve()
    master_svt = root / "database/master/servants.json"
    master_mc = root / "database/master/master_equips.json"
    if master_svt.is_file():
        try:
            return GameDataCatalog.from_master_db_files(
                servants_path=master_svt,
                master_equips_path=master_mc if master_mc.is_file() else None,
            )
        except Exception:
            pass
    servant_path = root / "refs/BBC/BBchannel/servant_info_CH.json"
    master_path = root / "refs/BBC/BBchannel/master_info.json"
    if not servant_path.is_file():
        return None
    try:
        return GameDataCatalog.from_bbchannel_files(
            servant_path=servant_path,
            master_path=master_path if master_path.is_file() else None,
        )
    except Exception:
        return None


def _load_plan_from_args(
    plan_path: str | None,
    fga_cmd: str | None,
    chaldea_url: str | None = None,
    *,
    project_root: Path | None = None,
) -> BattlePlan | None:
    provided = sum(x is not None for x in (plan_path, fga_cmd, chaldea_url))
    if provided > 1:
        raise PlanParseError("Specify at most one of --plan, --fga-cmd, or --chaldea-url")
    if chaldea_url is not None:
        catalog = _try_load_default_catalog(project_root)
        return import_chaldea_share_url(chaldea_url, catalog=catalog)
    if plan_path:
        if is_chaldea_share_url(plan_path):
            catalog = _try_load_default_catalog(project_root)
            return import_chaldea_share_url(plan_path, catalog=catalog)
        path = Path(plan_path)
        if path.suffix.lower() in {".fga", ".json"}:
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, ValueError) as exc:
                raise PlanParseError(f"cannot read JSON plan {path}: {exc}") from exc
            if not isinstance(raw, dict):
                raise PlanParseError("JSON battle plan must have an object at the top level")
            if is_chaldea_format(raw):
                catalog = _try_load_default_catalog(project_root)
                return import_chaldea_config(raw, catalog=catalog)
            return import_fga_config(raw)
        return load_plan_yaml(path)
    if fga_cmd is not None:
        return BattlePlan(name="cli-fga-cmd", waves=parse_fga_command(fga_cmd))
    return None


def _cmd_validate_plan(args: argparse.Namespace) -> int:
    try:
        plan = _load_plan_from_args(
            args.plan,
            args.fga_cmd,
            getattr(args, "chaldea_url", None),
            project_root=Path(getattr(args, "project_root", ".")),
        )
    except PlanParseError as exc:
        print(f"INVALID PLAN: {exc}", file=sys.stderr)
        return 1
    if plan is None:
        print(
            "ERROR: provide --plan <file>, --fga-cmd <dsl>, or --chaldea-url <url>",
            file=sys.stderr,
        )
        return 1

    print(f"Plan OK: {plan.name!r} | party={plan.party} | waves={len(plan.waves)}")
    print(f"Default Card Priority: {plan.default_card_priority.to_fga_string()}")
    if plan.support is not None:
        print(
            f"Support Policy: mode={plan.support.mode.value} "
            f"class={plan.support.support_class.value} "
            f"servants={plan.support.servants} ces={plan.support.craft_essences} "
            f"mlb={plan.support.mlb_only} friends_only={plan.support.friends_only}"
        )
    if plan.default_card_options is not None:
        opt = plan.default_card_options
        print(
            f"Default Card Options: servant_prio={opt.use_servant_priority} "
            f"brave={opt.brave_chain.value} chain={opt.use_chain_priority} "
            f"rearrange={opt.rearrange_cards} shuffle={opt.shuffle_mode.value}"
        )
    for wi, wave in enumerate(plan.waves, start=1):
        prio = wave.card_priority.to_fga_string() if wave.card_priority else "(default)"
        print(f"  Wave {wi} [priority={prio}]:")
        for ti, turn in enumerate(wave.turns, start=1):
            summary = [a.model_dump(mode="json") for a in turn.actions]
            print(f"    Turn {ti}: {summary}")
    return 0


def _build_support_policy_override(
    args: argparse.Namespace,
    plan: BattlePlan | None,
) -> SupportPolicy | None:
    support_name = getattr(args, "support_name", []) or []
    support_np_name = getattr(args, "support_np_name", []) or []
    exact_support_name = bool(getattr(args, "exact_support_name", False))
    support_ascension = getattr(args, "support_ascension", []) or []
    support_mlb_mode = getattr(args, "support_mlb_mode", None)
    support_min_level = getattr(args, "support_min_level", None)
    support_min_np = getattr(args, "support_min_np", None)
    support_min_class_score = getattr(args, "support_min_class_score", None)
    support_min_grand_score = getattr(args, "support_min_grand_score", None)
    support_min_skill = getattr(args, "support_min_skill", None)
    support_min_append = getattr(args, "support_min_append", None)
    support_grand = bool(getattr(args, "support_grand", False))
    support_grand_bond_ce = getattr(args, "support_grand_bond_ce", None)
    support_require_both_grand_ce = bool(getattr(args, "support_require_both_grand_ce", False))
    support_fallback = getattr(args, "support_fallback", None)
    support_swipes = getattr(args, "support_swipes", None)
    support_max_updates = getattr(args, "support_max_updates", None)

    has_cli_override = any(
        [
            args.support_mode is not None,
            args.support_class is not None,
            bool(args.support_servant),
            bool(support_name),
            bool(support_np_name),
            bool(support_ascension),
            bool(args.support_ce),
            args.support_mlb,
            support_mlb_mode is not None,
            args.support_friends_only,
            support_min_level is not None,
            support_min_np is not None,
            support_min_class_score is not None,
            support_min_grand_score is not None,
            support_min_skill is not None,
            support_min_append is not None,
            support_grand,
            support_grand_bond_ce is not None,
            support_require_both_grand_ce,
            support_fallback is not None,
            support_swipes is not None,
            support_max_updates is not None,
        ]
    )
    if not has_cli_override:
        return plan.support if plan is not None else None
    base = plan.support if (plan is not None and plan.support is not None) else SupportPolicy()
    updates: dict[str, object] = {}
    has_preferred_filter = any(
        [
            bool(args.support_servant),
            bool(support_name),
            bool(support_np_name),
            bool(support_ascension),
            bool(args.support_ce),
            args.support_mlb,
            support_mlb_mode is not None,
            args.support_friends_only,
            support_min_level is not None,
            support_min_np is not None,
            support_min_class_score is not None,
            support_min_grand_score is not None,
            support_min_skill is not None,
            support_min_append is not None,
            support_grand,
            support_grand_bond_ce is not None,
            support_require_both_grand_ce,
        ]
    )
    if args.support_mode is not None:
        updates["mode"] = SupportSelectionMode(args.support_mode)
    elif has_preferred_filter:
        updates["mode"] = SupportSelectionMode.PREFERRED
    if args.support_class is not None:
        updates["support_class"] = SupportClass(args.support_class)
    if args.support_servant:
        updates["servants"] = tuple(args.support_servant)
    if support_name:
        if exact_support_name:
            updates["servant_names"] = tuple(support_name)
        else:
            project_root = Path(getattr(args, "project_root", "."))
            catalog = _try_load_default_catalog(project_root)
            updates["servant_names"] = expand_servant_display_names(
                support_name,
                np_names=support_np_name,
                catalog=catalog,
            )
    if support_np_name:
        updates["np_names"] = tuple(support_np_name)
    if support_ascension:
        updates["ascension_portraits"] = tuple(support_ascension)
    if args.support_ce:
        updates["craft_essences"] = tuple(args.support_ce)
    if support_mlb_mode is not None:
        mode_val = MlbFilterMode(support_mlb_mode)
        updates["mlb_mode"] = mode_val
        updates["mlb_only"] = mode_val is MlbFilterMode.MLB_ONLY
    elif args.support_mlb:
        updates["mlb_only"] = True
        updates["mlb_mode"] = MlbFilterMode.MLB_ONLY
    if args.support_friends_only:
        updates["friends_only"] = True
    if support_min_level is not None:
        updates["min_servant_level"] = int(support_min_level)
    if support_min_np is not None:
        updates["min_np_level"] = int(support_min_np)
    if support_min_class_score is not None:
        updates["min_class_score"] = int(support_min_class_score)
    if support_min_grand_score is not None:
        updates["min_grand_score"] = int(support_min_grand_score)
    if support_grand or support_grand_bond_ce is not None or support_require_both_grand_ce:
        updates["grand_servant"] = True
    if support_grand_bond_ce is not None:
        updates["grand_bond_ce_effect"] = GrandBondCeEffect(support_grand_bond_ce)
    if support_require_both_grand_ce:
        updates["require_both_normal_and_reward_ce"] = True
    if support_min_skill is not None:
        s_vals = tuple(int(tok.strip()) for tok in support_min_skill.split(",") if tok.strip())
        if len(s_vals) != 3:
            raise PlanParseError("--support-min-skill must have exactly 3 comma-separated ints")
        updates["min_skill_levels"] = s_vals
    if support_min_append is not None:
        vals = tuple(int(tok.strip()) for tok in support_min_append.split(",") if tok.strip())
        if len(vals) != 5:
            raise PlanParseError("--support-min-append must have exactly 5 comma-separated ints")
        updates["min_append_levels"] = vals
    if support_fallback is not None:
        updates["fallback"] = SupportFallbackMode(support_fallback)
    if support_swipes is not None:
        updates["swipes_per_update"] = int(support_swipes)
    if support_max_updates is not None:
        updates["max_updates"] = int(support_max_updates)
    return SupportPolicy.model_validate({**base.model_dump(), **updates})


def _ensure_game_launched(
    *,
    mode: ControllerMode,
    bundle_id: str,
    window_keyword: str | None,
    address: str | None,
    window_id: int | None,
    enter_home_timeout_sec: float = 120.0,
) -> tuple[object, object]:
    """Launch PlayCover FGO if not running, wait for window, and tap through boot until home."""
    target = select_fgo_window(discover_playcover_windows(), keyword=window_keyword)
    if target is None or not target.playtools_address:
        print(f"Launching {bundle_id} via macOS LaunchServices...")
        launch_playcover_app(bundle_id)
        target = wait_for_fgo_window(window_keyword=window_keyword, timeout_sec=45.0)
        if target is None:
            raise RuntimeError("FGO window did not appear after launch")

    ctrl, picked = connect_live_controller(
        mode=mode,
        playtools_address=address or target.playtools_address,
        window_id=window_id if window_id is not None else target.window_id,
        window_keyword=window_keyword,
    )

    def _screencap():
        if ctrl.post_screencap().wait().succeeded:
            return ctrl.cached_image
        return None

    def _click(x: int, y: int) -> bool:
        return bool(ctrl.post_click(x, y).wait().succeeded)

    result = advance_boot_to_home(
        screencap_fn=_screencap,
        click_fn=_click,
        config=LaunchConfig(
            bundle_id=bundle_id,
            window_keyword=window_keyword,
            enter_home_timeout_sec=enter_home_timeout_sec,
        ),
    )
    print(
        f"Auto-launch: entered_home={result.entered_home} | reason={result.reason} | "
        f"taps={result.taps_sent} | confirms={result.confirmations_clicked}"
    )
    if not result.entered_home:
        raise RuntimeError(f"Auto-launch did not reach FGO home screen: {result.reason}")
    return ctrl, picked


def _cmd_launch(args: argparse.Namespace) -> int:
    try:
        _ensure_game_launched(
            mode=ControllerMode(args.mode),
            bundle_id=args.bundle_id,
            window_keyword=args.window_keyword,
            address=args.address,
            window_id=args.window_id,
            enter_home_timeout_sec=args.timeout,
        )
    except Exception as exc:
        print(f"ERROR launching FGO: {exc}", file=sys.stderr)
        return 1
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    if args.project_root:
        project_root = Path(args.project_root).resolve()
    else:
        cwd_root = Path(".").resolve()
        pkg_root = Path(__file__).resolve().parents[2]
        project_root = cwd_root if (cwd_root / "assets").is_dir() else pkg_root
    resource_dirs = default_resource_dirs(project_root, server=args.server)
    try:
        plan = _load_plan_from_args(
            args.plan,
            args.fga_cmd,
            args.chaldea_url,
            project_root=project_root,
        )
        support_policy = _build_support_policy_override(args, plan)
    except (PlanParseError, ValidationError, ValueError) as exc:
        print(f"ERROR loading battle plan/support policy: {exc}", file=sys.stderr)
        return 1
    support_templates_dir = (
        Path(args.support_templates_dir).resolve()
        if args.support_templates_dir
        else project_root / "assets" / "support_templates"
    )

    refill_policy: RefillPolicy | None = None
    if args.refill:
        apples = tuple(
            AppleKind(tok.strip().lower()) for tok in args.refill.split(",") if tok.strip()
        )
        refill_policy = RefillPolicy(
            enabled=True,
            preferred_apples=apples,
            max_apples=args.max_apples,
            allow_saint_quartz=args.allow_sq,
        )

    bond_guard: BondGuardConfig | None = None
    if args.stop_on_max_bond or args.stop_on_bond_9:
        ignored = tuple(
            int(tok.strip()) for tok in (args.ignore_bond_slots or "").split(",") if tok.strip()
        )
        bond_guard = BondGuardConfig(
            enabled=True,
            stop_on_max_bond=bool(args.stop_on_max_bond),
            stop_on_bond_9=args.stop_on_bond_9,
            bond_9_min_next_exp=args.bond_9_min_next_exp,
            ignore_slots=ignored,
        )

    drop_stop: DropStopConfig | None = None
    drop_templates: dict[str, Path] = {}
    if args.drop_stop:
        targets: list[DropStopTarget] = []
        for raw_spec in args.drop_stop:
            if "=" not in raw_spec:
                print(
                    f"ERROR: invalid --drop-stop {raw_spec!r}; expected name=path[:count]",
                    file=sys.stderr,
                )
                return 1
            name, rest = raw_spec.split("=", 1)
            if ":" in rest and rest.rsplit(":", 1)[1].isdigit():
                path_str, cnt_str = rest.rsplit(":", 1)
                count = int(cnt_str)
            else:
                path_str, count = rest, 1
            targets.append(DropStopTarget(name=name.strip(), target_count=count))
            drop_templates[name.strip()] = Path(path_str.strip())
        drop_stop = DropStopConfig(enabled=True, targets=tuple(targets))

    watchdog_cfg = (
        StuckWatchdogConfig(enabled=True, stuck_timeout_sec=args.stuck_timeout)
        if args.stuck_timeout > 0
        else None
    )

    teapot_mode = ToggleMode(args.teapot_mode) if args.teapot_mode else None
    storm_pod_mode = ToggleMode(args.storm_pod)

    if args.dry_check:
        res = load_resource_stack(resource_dirs)
        nodes = res.node_list
        print(
            f"Dry check OK | server={args.server} | bundles={[str(p) for p in resource_dirs]} | "
            f"nodes={len(nodes)} | plan={plan.name if plan else None} | "
            f"support={support_policy.mode.value if support_policy else 'first'} | "
            f"refill={refill_policy.preferred_apples if refill_policy else 'off'} | "
            f"bond_guard={bool(bond_guard)} | bond9={args.stop_on_bond_9} | "
            f"storm_pod={storm_pod_mode.value} | drop_stop={len(drop_templates)}"
        )
        if args.entry not in nodes:
            print(
                f"ERROR: entry node {args.entry!r} not found in loaded pipeline!",
                file=sys.stderr,
            )
            return 1
        print(f"Entry node {args.entry!r} verified.")
        return 0

    if args.auto_launch:
        ctrl, picked = _ensure_game_launched(
            mode=ControllerMode(args.mode),
            bundle_id=args.launch_bundle_id,
            window_keyword=args.window_keyword,
            address=args.address,
            window_id=args.window_id,
        )
    else:
        ctrl, picked = connect_live_controller(
            mode=ControllerMode(args.mode),
            playtools_address=args.address,
            window_id=args.window_id,
            window_keyword=args.window_keyword,
        )
    print(
        f"Connected ({args.mode}) to "
        f"{picked.window_title if picked else args.address or args.window_id}"
        + (f" | plan={plan.name!r}" if plan else " | mode=M1-basic")
        + (
            f" | support={support_policy.mode.value}/{support_policy.support_class.value}"
            if support_policy
            else ""
        )
    )
    runner = FgoRunner(
        RunnerConfig(
            resource_dirs=resource_dirs,
            log_dir=Path(args.log_dir),
            save_draw=args.save_draw,
            max_runs=args.max_runs,
            plan=plan,
            support_policy=support_policy,
            support_templates_dir=support_templates_dir,
            refill_policy=refill_policy,
            bond_guard=bond_guard,
            drop_stop=drop_stop,
            drop_templates=drop_templates,
            watchdog=watchdog_cfg,
            anomaly_guard=(
                None
                if getattr(args, "no_anomaly_guard", False)
                else AnomalyGuardConfig(
                    enabled=True,
                    screenshot_dir=Path(args.log_dir) / "anomalies",
                )
            ),
            skill_confirmation=args.skill_confirm,
            auto_disable_skill_confirm=args.auto_disable_skill_confirm,
            jitter_px=args.jitter_px,
            jitter_sec=args.jitter_sec,
            no_speedup_tap=args.no_speedup_tap,
            enable_telemetry=not args.no_telemetry,
            telemetry_db=Path(args.telemetry_db),
            teapot=args.teapot,
            max_teapots=args.max_teapots,
            teapot_mode=teapot_mode,
            storm_pod_mode=storm_pod_mode,
            max_storm_pods=args.max_storm_pods,
            close_repeat_on_stop=args.close_repeat_on_stop,
            auto_enter_last_quest=not args.no_auto_enter_last_quest,
        ),
        controller=ctrl,
    )
    ok = runner.run_task(entry=args.entry)
    print(
        f"Finished | ok={ok} | completed_runs={runner.stats.completed_runs} | "
        f"turns={runner.stats.turns_played} | reason={runner.stats.stop_reason or 'done'}"
    )
    return 0 if ok else 1


def _cmd_stats(args: argparse.Namespace) -> int:
    db_path = Path(args.db)
    if not db_path.exists():
        print(f"No telemetry database found at {db_path}")
        return 0
    with TelemetryStore(db_path) as store:
        if args.session:
            try:
                summary = store.get_session_summary(args.session)
            except KeyError:
                print(f"ERROR: session {args.session!r} not found", file=sys.stderr)
                return 1
            s = summary.session
            print(
                f"Session {s.session_id} | plan={s.plan_name!r} | status={s.status} | "
                f"runs={summary.completed_runs} (failed={summary.failed_runs}) | "
                f"avg={summary.avg_duration_sec:.1f}s | turns={summary.total_turns} | "
                f"teapots={summary.teapots_used}"
            )
            if summary.drop_totals:
                print(f"  Drops: {summary.drop_totals} | Rates: {summary.drop_rates}")
            if args.export_jsonl:
                lines = store.export_session_jsonl(args.session, Path(args.export_jsonl))
                print(f"Exported {lines} JSONL records -> {args.export_jsonl}")
            return 0

        g = store.get_global_stats()
        print(
            f"Global Stats ({db_path}) | sessions={g.total_sessions} | "
            f"completed_runs={g.total_completed_runs} | avg_run={g.avg_run_duration_sec:.1f}s | "
            f"turns={g.total_turns} | teapots={g.total_teapots_used}"
        )
        if g.drop_totals:
            print(f"  Total Drops: {g.drop_totals}")
        recent = store.list_recent_sessions(limit=args.limit)
        for sess in recent:
            print(
                f"  - {sess.session_id} | {sess.plan_name!r} | {sess.status} | {sess.started_at}"
            )
    return 0


def _cmd_task(args: argparse.Namespace) -> int:
    registry = create_default_task_registry()
    if args.task_cmd == "list":
        for plugin in registry.list_plugins():
            print(f"  {plugin.name:14s} [{plugin.kind.value:13s}] {plugin.description}")
        return 0

    if args.task_cmd == "plan-lottery":
        plugin = registry.get("lottery")
        assert isinstance(plugin, LotteryTaskPlugin)
        res = plugin.dry_run(
            LotteryConfig(
                target_boxes=args.boxes,
                reset_when_grand_prize_obtained=args.reset_on_grand_prize,
                auto_open_gift_box=not args.no_gift_box,
            )
        )
        print(f"Lottery plan OK | {res.metrics}")
        return 0

    if args.task_cmd == "plan-skills":
        plugin = registry.get("skill_upgrade")
        assert isinstance(plugin, SkillUpgradeTaskPlugin)
        try:
            targets = tuple(parse_skill_target_spec_string(spec) for spec in args.target)
            res = plugin.dry_run(SkillUpgradeConfig(targets=targets))
        except (ValueError, ValidationError) as exc:
            print(f"INVALID SKILL SPEC: {exc}", file=sys.stderr)
            return 1
        print(f"Skill upgrade plan OK | {res.metrics}")
        return 0

    if args.task_cmd == "plan-queue":
        path = Path(args.file)
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8"))
            config = DailyQueueConfig.model_validate(raw)
        except (OSError, yaml.YAMLError, ValidationError) as exc:
            print(f"INVALID QUEUE CONFIG: {exc}", file=sys.stderr)
            return 1
        steps = DailyQueuePlanner.plan_steps(config)
        total_ap = sum(step.estimated_ap for step in steps)
        print(
            f"Daily Queue {config.name!r} | steps={len(steps)} | "
            f"budget={config.ap_budget} | estimated_ap={total_ap}"
        )
        for idx, step in enumerate(steps, start=1):
            print(
                f"  {idx}. {step.item.name} [{step.item.kind.value}] "
                f"runs={step.planned_runs} ap={step.estimated_ap} teapot={step.item.teapot}"
            )
        return 0

    return 1


def _cmd_lookup(args: argparse.Namespace) -> int:
    if args.project_root:
        project_root = Path(args.project_root).resolve()
    else:
        cwd_root = Path(".").resolve()
        pkg_root = Path(__file__).resolve().parents[2]
        project_root = cwd_root if (cwd_root / "assets").is_dir() else pkg_root
    if args.servant_db or args.master_db:
        servant_path = (
            Path(args.servant_db)
            if args.servant_db
            else project_root / "database/master/servants.json"
        )
        master_path = (
            Path(args.master_db)
            if args.master_db
            else project_root / "database/master/master_equips.json"
        )
        if not servant_path.is_file():
            print(f"ERROR: servant metadata DB not found at {servant_path}", file=sys.stderr)
            return 1
        catalog = GameDataCatalog.from_bbchannel_files(
            servant_path=servant_path,
            master_path=master_path if master_path.is_file() else None,
        )
    else:
        catalog = _try_load_default_catalog(project_root)
        if catalog is None or not catalog.servants:
            print(
                f"ERROR: servant metadata DB not found under {project_root / 'database/master'}",
                file=sys.stderr,
            )
            return 1
    matches = catalog.search_servants(args.query, limit=args.limit)
    if not matches:
        print(f"No servants matched {args.query!r}")
        return 0
    for s in matches:
        np_str = s.np_color.value if s.np_color else "unknown"
        skills = [
            f"S{i + 1}:{n}({k.value})"
            for i, (n, k) in enumerate(zip(s.skill_names, s.skill_target_kinds, strict=False))
        ]
        print(
            f"  {s.name} [{s.servant_class} {s.rarity}★ NP={np_str}] | "
            f"aliases={list(s.aliases)} | {', '.join(skills)}"
        )
    return 0


def _cmd_web(args: argparse.Namespace) -> int:
    import threading
    import webbrowser

    import uvicorn

    from fgo_maa.web import create_app
    from fgo_maa.web.app import _ensure_macos_display_init

    _ensure_macos_display_init()

    if args.project_root:
        project_root = Path(args.project_root).resolve()
    else:
        cwd_root = Path(".").resolve()
        pkg_root = Path(__file__).resolve().parents[2]
        project_root = cwd_root if (cwd_root / "assets").is_dir() else pkg_root
    app = create_app(
        project_root=project_root,
        master_db_dir=Path(args.master_db_dir) if getattr(args, "master_db_dir", None) else None,
        user_data_dir=Path(args.user_data_dir) if getattr(args, "user_data_dir", None) else None,
        telemetry_db=Path(args.telemetry_db) if args.telemetry_db else None,
        presets_path=Path(args.presets) if args.presets else None,
        log_dir=Path(args.log_dir) if args.log_dir else None,
    )
    url = f"http://127.0.0.1:{args.port}"
    print(f"FGO-MAA Local Web Console listening on {url} (localhost only)", flush=True)
    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="info")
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
    probe.add_argument("--address", help="PlayTools TCP address, e.g. localhost:1718")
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

    capture = subparsers.add_parser(
        "capture",
        help="Capture a 1280x720 lossless PNG fixture from live PlayCover FGO",
    )
    capture.add_argument("scene", help="Scene name, e.g. support, party, battle_idle, drops")
    capture.add_argument(
        "--mode",
        choices=["hybrid", "playcover", "macos"],
        default="hybrid",
        help="Controller channel (default: hybrid)",
    )
    capture.add_argument("--address", help="PlayTools TCP address override")
    capture.add_argument("--window-id", type=int, help="macOS CGWindowID override")
    capture.add_argument("--window-keyword", help="Substring to match target window")
    capture.add_argument(
        "--fixtures-dir",
        default="tests/fixtures",
        help="Root directory for scene fixtures (default: tests/fixtures)",
    )
    capture.add_argument("--out", help="Explicit output PNG path (overrides --fixtures-dir/scene)")
    capture.set_defaults(func=_cmd_capture)

    crop = subparsers.add_parser(
        "crop",
        help="Crop a lossless PNG template from a 720p fixture screenshot",
    )
    crop.add_argument("source", help="Source PNG path")
    crop.add_argument("x", type=int)
    crop.add_argument("y", type=int)
    crop.add_argument("width", type=int)
    crop.add_argument("height", type=int)
    crop.add_argument("dest", help="Output template PNG path")
    crop.set_defaults(func=_cmd_crop)

    run = subparsers.add_parser(
        "run",
        help="Run a MaaFramework pipeline task (default: M1 OuterLoop_Start)",
    )
    run.add_argument(
        "entry",
        nargs="?",
        default="OuterLoop_Start",
        help="Pipeline entry node name (default: OuterLoop_Start)",
    )
    run.add_argument("--server", default="cn", help="Server resource overlay (default: cn)")
    run.add_argument("--mode", choices=["hybrid", "playcover", "macos"], default="hybrid")
    run.add_argument("--address", help="PlayTools TCP address override")
    run.add_argument("--window-id", type=int, help="macOS CGWindowID override")
    run.add_argument("--window-keyword", help="Substring to match target window")
    run.add_argument(
        "--max-runs",
        type=int,
        default=1,
        help="Max runs before clean stop (default: 1)",
    )
    run.add_argument("--plan", help="Path to YAML, .fga/.json, or Chaldea Laplace share URL")
    run.add_argument("--fga-cmd", help="Inline FGA AutoSkill command string, e.g. 'a1b14,#,5,#,6'")
    run.add_argument(
        "--chaldea-url",
        help="Chaldea Laplace share URL (https://link.chaldea.center/laplace/share?data=...)",
    )
    run.add_argument(
        "--support-mode",
        choices=[m.value for m in SupportSelectionMode],
        help="Override support selection mode (first / preferred / manual)",
    )
    run.add_argument(
        "--support-class",
        choices=[c.value for c in SupportClass],
        help="Target support class tab (e.g. caster, archer, all)",
    )
    run.add_argument(
        "--support-servant",
        action="append",
        default=[],
        help="Preferred support servant template name (repeatable)",
    )
    run.add_argument(
        "--support-name",
        action="append",
        default=[],
        help=(
            "Preferred support servant name matched via OCR (repeatable; auto-expands "
            "same-kit ascension renames unless --exact-support-name is set)"
        ),
    )
    run.add_argument(
        "--support-np-name",
        action="append",
        default=[],
        help=(
            "Preferred support Noble Phantasm name matched via OCR (repeatable; combines "
            "with --support-name to distinguish multi-kit forms like Melusine/Ptolemy)"
        ),
    )
    run.add_argument(
        "--exact-support-name",
        action="store_true",
        help="Disable auto-expansion of multi-ascension display names for --support-name",
    )
    run.add_argument(
        "--support-ascension",
        action="append",
        default=[],
        help="Optional specific ascension portrait template name (repeatable)",
    )
    run.add_argument(
        "--support-ce",
        action="append",
        default=[],
        help="Preferred support CE template name (repeatable)",
    )
    run.add_argument(
        "--support-mlb",
        action="store_true",
        help="Require MLB (limit-broken) CE on support",
    )
    run.add_argument(
        "--support-mlb-mode",
        choices=[m.value for m in MlbFilterMode],
        help="3-state MLB filter: any / mlb_only / non_mlb_only",
    )
    run.add_argument(
        "--support-min-level",
        type=int,
        help="Minimum support servant level matched via OCR (e.g. 120)",
    )
    run.add_argument(
        "--support-min-np",
        type=int,
        help="Minimum support NP level 1..5 matched via OCR",
    )
    run.add_argument(
        "--support-min-class-score",
        type=int,
        help="Minimum Class Score / Star Chart value (e.g. 62)",
    )
    run.add_argument(
        "--support-min-grand-score",
        type=int,
        help="Minimum Grand Star Chart score in Grand Battle (e.g. 16 for '+62/+16')",
    )
    run.add_argument(
        "--support-grand",
        action="store_true",
        help="Require Grand Battle 3-CE support row",
    )
    run.add_argument(
        "--support-grand-bond-ce",
        choices=[e.value for e in GrandBondCeEffect],
        help="Grand Battle Bond CE effect filter: ignore / default / np_50",
    )
    run.add_argument(
        "--support-require-both-grand-ce",
        action="store_true",
        help="In Grand Battle, require both Normal CE and Reward CE slots to match",
    )
    run.add_argument(
        "--support-min-skill",
        help="Minimum 3 active skill levels comma-separated, e.g. '10,10,10' or '10,0,10'",
    )
    run.add_argument(
        "--support-min-append",
        help="Minimum 5 append skill levels comma-separated, e.g. '0,10,0,0,10'",
    )
    run.add_argument(
        "--support-friends-only",
        action="store_true",
        help="Only pick supports from friends list (off by default; friends still preferred first)",
    )
    run.add_argument(
        "--support-fallback",
        choices=[m.value for m in SupportFallbackMode],
        help="Action if no matching support is found after refreshes (default: manual)",
    )
    run.add_argument(
        "--support-swipes",
        type=int,
        help="Max downward swipes per refresh pass (default: 18; stops early at list bottom)",
    )
    run.add_argument(
        "--support-max-updates",
        type=int,
        help="Max support list refreshes before stopping (default: 5, max: 30)",
    )
    run.add_argument(
        "--support-templates-dir",
        help="Directory with servants/ & ces/ templates (default: assets/support_templates)",
    )
    run.add_argument(
        "--skill-confirm",
        action="store_true",
        help="Set if in-game skill confirmation dialog is enabled",
    )
    run.add_argument(
        "--auto-disable-skill-confirm",
        action="store_true",
        help="If a skill confirmation dialog pops up unexpectedly, disable it in Battle Settings",
    )
    run.add_argument(
        "--teapot",
        action="store_true",
        help="Auto-enable Starlight Teapot (星见茶壶) before entering battle",
    )
    run.add_argument(
        "--teapot-mode",
        choices=[m.value for m in ToggleMode],
        help="Explicit Starlight Teapot toggle policy (ignore / on / off)",
    )
    run.add_argument(
        "--max-teapots",
        type=int,
        default=0,
        help="Max teapots to consume in this session (0 = unlimited)",
    )
    run.add_argument(
        "--storm-pod",
        choices=[m.value for m in ToggleMode],
        default=ToggleMode.IGNORE.value,
        help="Storm Pod / 星光之砂 toggle policy (ignore / on / off)",
    )
    run.add_argument(
        "--max-storm-pods",
        type=int,
        default=0,
        help="Max Storm Pods to consume in this session (0 = unlimited)",
    )
    run.add_argument(
        "--close-repeat-on-stop",
        action="store_true",
        help="Click Close on the Repeat Quest dialog when stopping to return to quest list",
    )
    run.add_argument(
        "--no-auto-enter-last-quest",
        action="store_true",
        help="Disable auto-clicking top '上次执行' quest row when starting from quest list",
    )
    run.add_argument(
        "--auto-launch",
        action="store_true",
        help="Launch PlayCover FGO and tap through update popups until home screen before running",
    )
    run.add_argument(
        "--launch-bundle-id",
        default="com.bilibili.fatego",
        help="Bundle ID to open when --auto-launch is set (default: com.bilibili.fatego)",
    )
    run.add_argument(
        "--telemetry-db",
        default="debug/telemetry.db",
        help="SQLite telemetry database path (default: debug/telemetry.db)",
    )
    run.add_argument(
        "--no-telemetry",
        action="store_true",
        help="Disable SQLite telemetry recording for this run",
    )
    run.add_argument(
        "--refill",
        help="Comma-separated apple fallback order, e.g. 'gold,silver,bronze' (off by default)",
    )
    run.add_argument(
        "--max-apples",
        type=int,
        default=0,
        help="Max AP refill apples to consume in this session (0 = unlimited)",
    )
    run.add_argument(
        "--allow-sq",
        action="store_true",
        help="Explicitly unlock Saint Quartz consumption if listed in --refill",
    )
    run.add_argument(
        "--stop-on-max-bond",
        action="store_true",
        help="Stop cleanly after finishing a run if any non-ignored servant hits max bond",
    )
    run.add_argument(
        "--stop-on-bond-9",
        action="store_true",
        help="Stop cleanly after finishing a run if any non-ignored servant hits Bond 9",
    )
    run.add_argument(
        "--bond-9-min-next-exp",
        type=int,
        default=180_000,
        help="Min NEXT bond EXP required by OCR to confirm Bond 9->10 (default: 180000)",
    )
    run.add_argument(
        "--ignore-bond-slots",
        default="",
        help="Comma-separated 1-based bond slots (1..5) to ignore for max-bond stop, e.g. '1,2'",
    )
    run.add_argument(
        "--drop-stop",
        action="append",
        default=[],
        help="Stop when target drop template reaches count, e.g. 'ce=assets/drop_ce.png:1'",
    )
    run.add_argument(
        "--no-anomaly-guard",
        action="store_true",
        help=(
            "Disable global anomaly protection (day-reset, login FP popup, "
            "maintenance, network error, blank/crash, controller disconnect)"
        ),
    )
    run.add_argument(
        "--stuck-timeout",
        type=float,
        default=0.0,
        help="Save stuck evidence screenshot if screen is stagnant for N seconds (0 = disabled)",
    )
    run.add_argument(
        "--jitter-px",
        type=int,
        default=0,
        help="Randomize battle tap coordinates by +/-N pixels (default: 0)",
    )
    run.add_argument(
        "--jitter-sec",
        type=float,
        default=0.0,
        help="Add random 0..N seconds jitter to battle action delays (default: 0.0)",
    )
    run.add_argument(
        "--no-speedup-tap",
        action="store_true",
        help="Disable extra tap to speed up skill animations",
    )
    run.add_argument(
        "--save-draw",
        action="store_true",
        help="Save MaaFramework recognition debug draws",
    )
    run.add_argument("--log-dir", default="debug/maa_logs", help="MaaFramework log directory")
    run.add_argument("--project-root", default=".", help="Project root containing assets/")
    run.add_argument(
        "--dry-check",
        action="store_true",
        help="Load and validate resource bundles + entry node offline without connecting",
    )
    run.set_defaults(func=_cmd_run)

    val = subparsers.add_parser(
        "validate-plan",
        help="Parse and inspect a YAML, FGA (.fga/.json), Chaldea JSON, or Laplace share URL",
    )
    val.add_argument("--plan", help="Path to YAML, .fga, Chaldea .json, or Laplace share URL")
    val.add_argument("--fga-cmd", help="Inline FGA AutoSkill command string")
    val.add_argument("--chaldea-url", help="Chaldea Laplace share URL")
    val.add_argument("--project-root", default=".", help="Project root for metadata DB lookup")
    val.set_defaults(func=_cmd_validate_plan)

    launch = subparsers.add_parser(
        "launch",
        help="Launch PlayCover FGO and click through logos/update confirmations until home",
    )
    launch.add_argument("--bundle-id", default="com.bilibili.fatego")
    launch.add_argument("--mode", choices=["hybrid", "playcover", "macos"], default="hybrid")
    launch.add_argument("--address", help="PlayTools TCP address override")
    launch.add_argument("--window-id", type=int, help="macOS CGWindowID override")
    launch.add_argument("--window-keyword", help="Substring to match target window")
    launch.add_argument("--timeout", type=float, default=120.0, help="Max seconds to wait for home")
    launch.set_defaults(func=_cmd_launch)

    stats = subparsers.add_parser(
        "stats",
        help="Inspect SQLite farming telemetry (runs, durations, teapots, drops)",
    )
    stats.add_argument("--db", default="debug/telemetry.db", help="Telemetry SQLite DB path")
    stats.add_argument("--session", help="Inspect a specific session ID")
    stats.add_argument("--limit", type=int, default=10, help="Max recent sessions to list")
    stats.add_argument("--export-jsonl", help="Export --session records to a JSONL file")
    stats.set_defaults(func=_cmd_stats)

    task = subparsers.add_parser(
        "task",
        help="Inspect and dry-run standalone extension task plugins (lottery/skills/queue)",
    )
    task_sub = task.add_subparsers(dest="task_cmd", required=True)
    task_sub.add_parser("list", help="List all registered extension task plugins")

    lot = task_sub.add_parser("plan-lottery", help="Validate and preview lottery box settings")
    lot.add_argument("--boxes", type=int, default=10, help="Target boxes to open")
    lot.add_argument("--reset-on-grand-prize", action="store_true")
    lot.add_argument("--no-gift-box", action="store_true")

    sk = task_sub.add_parser("plan-skills", help="Preview normal + append skill upgrade steps")
    sk.add_argument(
        "--target",
        action="append",
        required=True,
        help="Skill target spec, e.g. normal:1:1->10 or append:2:1->9",
    )

    dq = task_sub.add_parser("plan-queue", help="Validate and schedule a YAML/JSON daily queue")
    dq.add_argument("file", help="Path to daily queue YAML or JSON file")
    task.set_defaults(func=_cmd_task)

    lookup = subparsers.add_parser(
        "lookup",
        help="Search servant metadata by name or alias (NP color, skill names & target types)",
    )
    lookup.add_argument("query", help="Servant name, alias (e.g. 学妹/帝王花), or SN")
    lookup.add_argument("--limit", type=int, default=5, help="Max matches to display")
    lookup.add_argument("--project-root", default=".", help="Project root path")
    lookup.add_argument("--servant-db", help="Optional path to servant metadata JSON")
    lookup.add_argument("--master-db", help="Optional path to master equip metadata JSON")
    lookup.set_defaults(func=_cmd_lookup)

    web = subparsers.add_parser(
        "web",
        help="Launch the local-only Web Console on http://127.0.0.1:<port>",
    )
    web.add_argument("--port", type=int, default=8765, help="Local HTTP port (default: 8765)")
    web.add_argument(
        "--project-root",
        default=None,
        help="Project root path (auto-detected if omitted)",
    )
    web.add_argument(
        "--master-db-dir",
        help="Optional override path for shared offline Master DB (default: database/master)",
    )
    web.add_argument(
        "--user-data-dir",
        help="Optional override path for personal user data DB (default: user_data)",
    )
    web.add_argument("--telemetry-db", help="Optional override path for telemetry SQLite DB")
    web.add_argument("--presets", help="Optional override path for presets JSON file")
    web.add_argument("--log-dir", help="Optional override path for MaaFramework logs & anomalies")
    web.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not automatically open the browser tab on startup",
    )
    web.set_defaults(func=_cmd_web)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
