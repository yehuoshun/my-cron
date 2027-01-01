"""示例任务：打印当前时间，验证 cron → workflow → 任务 整条链路。"""

from datetime import datetime, timedelta, timezone


def main() -> None:
    now = datetime.now(timezone.utc)
    beijing = now + timedelta(hours=8)
    print(
        f"[hello] 任务跑起来了：UTC {now:%Y-%m-%d %H:%M:%S} / "
        f"北京时间 {beijing:%Y-%m-%d %H:%M:%S}"
    )


if __name__ == "__main__":
    main()
