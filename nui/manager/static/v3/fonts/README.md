# Self-hosted fonts (P3-8)

These three variable WOFF2 files replace the previous Google Fonts CDN
dependency. All are Open Font License (OFL-1.1) — redistribution permitted.

| File | Family | Used for | Source |
|------|--------|----------|--------|
| `inter-tight-var.woff2` | Inter Tight | `--font-ui` body text, UI controls | Google Fonts → `fonts.gstatic.com/s/intertight/v9/` |
| `fraunces-var.woff2` | Fraunces | `--font-display` page titles + KPI values | Google Fonts → `fonts.gstatic.com/s/fraunces/v38/` |
| `jetbrains-mono-var.woff2` | JetBrains Mono | `--font-mono` prices, identifiers, code | Google Fonts → `fonts.gstatic.com/s/jetbrainsmono/v24/` |

All three are variable fonts (`font-weight: 100 900` range). Only the
`U+0000-00FF` latin subset is shipped — ~111 KB total.

## Refresh procedure

Google Fonts ships new revisions occasionally (new `vNN` path segment). If
you want to refresh:

```bash
cd nautilus_ui/manager/static/v3/fonts

UA='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36'

# Grab the CSS with woff2 URLs
curl -sS -A "$UA" 'https://fonts.googleapis.com/css2?family=Inter+Tight:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&family=Fraunces:wght@400;500;600&display=swap' > /tmp/fonts.css

# Each variable font's latin subset is the block whose unicode-range starts with U+0000-00FF.
# Extract + download (one file per family).
```

## License

- Inter Tight — OFL-1.1 (Rasmus Andersson / Google)
- Fraunces — OFL-1.1 (Undercase Type)
- JetBrains Mono — OFL-1.1 (JetBrains s.r.o.)
