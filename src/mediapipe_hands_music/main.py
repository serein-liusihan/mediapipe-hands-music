"""Run a dependency-free demonstration of the unified pipeline."""

from __future__ import annotations

from .demo import DemoGestureRecognizer, DemoPlayer, DemoUI
from .service import GestureMusicService


def main() -> None:
    service = GestureMusicService(DemoGestureRecognizer(), DemoPlayer(), DemoUI())
    service.start()
    try:
        for _ in range(5):
            service.run_once()
    finally:
        service.stop()


if __name__ == "__main__":
    main()
