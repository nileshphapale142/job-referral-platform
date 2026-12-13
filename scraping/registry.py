from scraping.base import AdapterNotFoundError, BaseJobScraperAdapter

_ADAPTER_REGISTRY: dict[str, type[BaseJobScraperAdapter]] = {}


def register_adapter(adapter_id: str):
    """Decorator to register an adapter class under its unique adapter_id."""
    def decorator(cls: type[BaseJobScraperAdapter]) -> type[BaseJobScraperAdapter]:
        cls.adapter_id = adapter_id
        _ADAPTER_REGISTRY[adapter_id] = cls
        return cls
    return decorator


def get_adapter(adapter_id: str) -> BaseJobScraperAdapter:
    """Instantiate a registered adapter by ID."""
    # Ensure built-in adapters are imported and registered
    import scraping.adapters.greenhouse  # noqa: F401
    import scraping.adapters.amazon # noqa: F401  
    
    adapter_cls = _ADAPTER_REGISTRY.get(adapter_id)
    if not adapter_cls:
        raise AdapterNotFoundError(
            f"No adapter registered for adapter_id='{adapter_id}'. "
            f"Available: {list(_ADAPTER_REGISTRY.keys())}"
        )
    return adapter_cls()