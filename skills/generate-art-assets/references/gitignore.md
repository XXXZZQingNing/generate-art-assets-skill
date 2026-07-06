# Git Ignore Guidance

Keep generated secrets and disposable outputs out of source control.

## Recommended Snippet

```gitignore
# Generate Art Assets local config and generated batches
.generate-art-assets/
GeneratedArt/
generated-art/
art-manifest.local.json
metadata.jsonl

# Python execution artifacts
__pycache__/
*.pyc
```

The real config path is outside the repository by default:

```text
%USERPROFILE%/.generate-art-assets/config.json
```

Only commit curated final assets that the project intentionally owns.
