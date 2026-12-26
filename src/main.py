"""心晴教研 CLI：高校心理健康教育课程教学设计助手（教师端，非临床）。"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
from typing import Sequence
if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.config import load_config
from src.errors import ConfigError, TeachingAgentError
from src.llm_client import LLMClient
from src.memory import MemoryStore
from src.orchestrator import TeachingAssistant
ROOT = Path(__file__).resolve().parents[1]


def _stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try: stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception: pass


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="心晴教研：大学生心理健康教育课程教学设计智能体（教师端）")
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("plan", help="根据教师需求生成并审稿一节45分钟课程教案")
    c.add_argument("--teacher", required=True, help="化名英文ID，如 li_teacher；不要用真名学号")
    c.add_argument("--message")
    c.add_argument("--message-file")
    c.add_argument("--name", default="老师")
    c.add_argument("--consent", action="store_true", help="首次保存教师教学偏好前的明确同意")
    c.add_argument("--ephemeral", action="store_true", help="本次不读写长期偏好")
    c.add_argument("--config", default=str(ROOT / "config.yaml"))
    for name in ["show", "history", "delete"]:
        x = sub.add_parser(name); x.add_argument("--teacher", required=True); x.add_argument("--config", default=str(ROOT / "config.yaml"))
        if name == "delete": x.add_argument("--yes", action="store_true", help="确认删除该化名的教师偏好和会话记录")
    l = sub.add_parser("list-teachers"); l.add_argument("--config", default=str(ROOT / "config.yaml"))
    return p


def main(argv: Sequence[str] | None = None) -> int:
    _stdio(); args = parser().parse_args(argv)
    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env", override=False)
    except ImportError:
        pass
    try:
        cfg = load_config(Path(args.config).resolve())
        store = MemoryStore(ROOT / cfg.storage.teacher_dir, ROOT / cfg.storage.session_dir, cfg.agent.max_memory_summaries)
        if args.command == "show":
            m = store.load(args.teacher)
            if not m: print("未找到该化名的教师偏好记忆。"); return 1
            ctx = store.memory_context(m); print("=== 教师长期偏好（仅课程演示） ==="); print(json.dumps({"teacher_id": m.teacher_id, "display_name": m.display_name, "consent": m.consent, "interaction_count": m.interaction_count, "updated_at": m.updated_at, **ctx}, ensure_ascii=False, indent=2)); return 0
        if args.command == "history":
            records = sorted((ROOT / cfg.storage.session_dir).glob(f"{store.valid_id(args.teacher)}_*.json"))
            if not records: print("暂无该化名的会话记录。"); return 1
            for p in records:
                r = json.loads(p.read_text(encoding="utf-8")); print(f"{r['session_id']} | {r['mode']} | approved={r['approved']} | revision={r['revision_count']} | memory_updated={r['memory_updated']} | scope={r['scope']['level']} | tools={[t['tool'] for t in r['tool_trace']]}")
            return 0
        if args.command == "list-teachers":
            ids = sorted(p.stem for p in store.teacher_dir.glob("*.json")); print("本地化名教师：" + (", ".join(ids) if ids else "(无)")); return 0
        if args.command == "delete":
            if not args.yes:
                print("[需要确认] 删除将清除该化名的教学偏好、教案摘要与会话记录，且不可恢复。确认请加 --yes。", file=sys.stderr); return 2
            print(json.dumps(store.delete_teacher(args.teacher), ensure_ascii=False)); return 0
        if args.message_file:
            message = Path(args.message_file).read_text(encoding="utf-8-sig")
        elif args.message is not None:
            message = args.message
        else:
            message = sys.stdin.read()
        llm = LLMClient(cfg.llm)
        print("=" * 76); print("心晴教研 · 大学生心理健康教育课程教学设计智能体（教师端课程演示）"); print("定位：教学辅助；不诊断/不筛查/不治疗具体学生，不替代学校心理服务与伦理审查。"); print("=" * 76)
        assistant = TeachingAssistant(cfg, ROOT, llm, print)
        rec = assistant.process(args.teacher, message, display_name=args.name, consent=args.consent, ephemeral=args.ephemeral)
        print("\n" + "=" * 76 + "\n给教师的教案交付稿\n" + "=" * 76); print(rec.final_response)
        print("\n" + "=" * 76 + "\n本次运行摘要（脱敏元数据）\n" + "=" * 76)
        print(f"session_id={rec.session_id} mode={rec.mode} approved={rec.approved} revisions={rec.revision_count} memory_updated={rec.memory_updated} tools={[t.tool for t in rec.tool_trace]} elapsed={rec.elapsed_seconds}s")
        if rec.review: print(f"review: alignment={rec.review.alignment_score} safety={rec.review.safety_score} feasibility={rec.review.feasibility_score} assessment={rec.review.assessment_score}")
        return 0 if rec.approved else 1
    except ConfigError as exc:
        print(f"[配置错误] {exc}", file=sys.stderr); return 1
    except TeachingAgentError as exc:
        print(f"[运行失败] {exc}", file=sys.stderr); return 1
    except Exception as exc:
        print(f"[运行失败] {type(exc).__name__}: {exc}", file=sys.stderr); return 1


if __name__ == "__main__":
    raise SystemExit(main())
