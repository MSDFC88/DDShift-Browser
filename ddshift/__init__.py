__version__ = "2027.1.0113"

__all__ = [
    "__version__",
    "DDShiftClient",
    "DDShiftError",
    "StandaloneBrowser",
    "build_kernel_args",
    "ensure_kernel",
    "install_kernel",
    "launch_browser",
]


def __getattr__(name: str):
    if name in ("DDShiftClient", "DDShiftError"):
        from . import client

        return getattr(client, name)
    if name in (
        "StandaloneBrowser",
        "build_kernel_args",
        "ensure_kernel",
        "install_kernel",
        "launch_browser",
    ):
        from . import standalone

        return getattr(standalone, name)
    raise AttributeError(f"module 'ddshift' has no attribute {name!r}")
