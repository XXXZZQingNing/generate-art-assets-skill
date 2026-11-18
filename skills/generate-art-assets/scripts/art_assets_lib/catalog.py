"""Model catalog: the single source of truth for use-case categories, workflow
steps, and the models a human may pick for each step.

The catalog lives in ``catalog.json`` at the skill root and is shared with the
Electron config app. The AI chooses the category/step and writes prompts and
ratios; the human picks which model each step uses (stored under
``config["use_cases"][category][step]``).
"""

import json
from pathlib import Path

_CATALOG_CACHE = {}


def catalog_path():
    # art_assets_lib/ -> scripts/ -> generate-art-assets/catalog.json
    return Path(__file__).resolve().parents[2] / "catalog.json"


def load_catalog(path=None):
    path = Path(path or catalog_path())
    key = str(path)
    cached = _CATALOG_CACHE.get(key)
    if cached is None:
        cached = json.loads(path.read_text(encoding="utf-8"))
        _CATALOG_CACHE[key] = cached
    return cached


def categories(catalog=None):
    return (catalog or load_catalog()).get("categories", [])


def category(category_id, catalog=None):
    for item in categories(catalog):
        if item["id"] == category_id:
            return item
    return None


def step(category_id, step_id, catalog=None):
    found = category(category_id, catalog)
    if not found:
        return None
    for item in found.get("steps", []):
        if item["id"] == step_id:
            return item
    return None


def models_for(category_id, step_id, catalog=None):
    found = step(category_id, step_id, catalog)
    return list(found.get("models", [])) if found else []


def default_model(category_id, step_id, catalog=None):
    models = models_for(category_id, step_id, catalog)
    if not models:
        return None
    for model in models:
        if model.get("default"):
            return model
    return models[0]


def find_model(category_id, step_id, provider, model, catalog=None):
    for item in models_for(category_id, step_id, catalog):
        if item["provider"] == provider and item["model"] == model:
            return item
    return None


def default_use_cases(catalog=None):
    """Build the ``use_cases`` config block from the catalog defaults.

    Every step gets its default ``{provider, model}`` so the CLI can resolve a
    provider even before the human touches the Electron config app.
    """
    catalog = catalog or load_catalog()
    block = {}
    for cat in categories(catalog):
        steps = {}
        for item in cat.get("steps", []):
            chosen = default_model(cat["id"], item["id"], catalog)
            if chosen:
                steps[item["id"]] = {"provider": chosen["provider"], "model": chosen["model"]}
        block[cat["id"]] = steps
    return block


def resolve(config, category_id, step_id, catalog=None):
    """Resolve the chosen catalog model entry for a use-case step.

    Order: the human's saved choice in ``config["use_cases"]`` (validated
    against the catalog), otherwise the catalog default. Returns the full
    catalog entry (provider, model, path/variant/kind/...) so providers have the
    routing hints they need.
    """
    catalog = catalog or load_catalog()
    if category(category_id, catalog) is None:
        raise ValueError(f"Unknown use-case category: {category_id}")
    if step(category_id, step_id, catalog) is None:
        raise ValueError(f"Unknown step '{step_id}' in use-case '{category_id}'")
    selection = ((config.get("use_cases") or {}).get(category_id) or {}).get(step_id) or {}
    provider = selection.get("provider")
    model = selection.get("model")
    if provider and model:
        entry = find_model(category_id, step_id, provider, model, catalog)
        if entry is None:
            raise ValueError(
                f"Selected model {provider}/{model} is not a valid choice for "
                f"{category_id}.{step_id}. See catalog.json."
            )
        return dict(entry)
    chosen = default_model(category_id, step_id, catalog)
    if chosen is None:
        raise ValueError(f"No models defined for {category_id}.{step_id}")
    return dict(chosen)
