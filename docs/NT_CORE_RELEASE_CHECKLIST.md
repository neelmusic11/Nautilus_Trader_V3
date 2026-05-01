# Canonical NT Core Release Checklist

This is the NT-V3 standard release path for the modified vendored
`nautilus_core/`. It is designed to match the normal vendor pattern:

1. Build canonical binary artifacts in CI.
2. Publish those artifacts to GitHub.
3. Build deployment images from those exact artifacts.
4. Deploy by pulling images, not by recompiling on every operator machine.

`vendor` mode remains an emergency fallback only. It is not the canonical
runtime for managed `reduce_position` or native execution reconciliation.

## Release model

- **Source of truth**: `nautilus_core/` vendored in this repo
- **Canonical binary**: CI-built `nautilus_trader` wheels
- **Canonical deployment artifact**: GHCR runner image built from those wheels
- **Fallback artifact**: upstream vendor wheel / vendor runner mode

## Maintainer checklist

### A. Before cutting a release

- [ ] Confirm `nautilus_core/` changes are committed and tested
- [ ] Confirm strategy/runtime guards still disable `vendor` mode for managed reduce/reconciliation
- [ ] Run the targeted NT core / SDK / reconciliation regression tests
- [ ] Confirm docs mention the trusted runtime modes:
  - `local`
  - `release-wheel`
  - `vendor` fallback only

### B. Canonical artifact build

- [ ] Build Linux `amd64` NT core wheel in CI
- [ ] Build Linux `arm64` NT core wheel in CI
- [ ] Generate `SHA256SUMS.txt` for all wheel artifacts
- [ ] Upload wheels + checksums to the GitHub Release for the tag

### C. Canonical image build

- [ ] Download the wheel artifacts in CI
- [ ] Build `nt-v3-nautilus-runner` in `release-wheel` mode
- [ ] Build the remaining platform images
- [ ] Push all images to GHCR
- [ ] Generate build provenance attestations

### D. Deployment contract

- [ ] New deployments should prefer GHCR images built from the canonical wheels
- [ ] Contributor/dev deployments may still use `NT_CORE_BUILD_MODE=local`
- [ ] `vendor` mode must stay opt-in and degraded
- [ ] Any operator using vendor runtime must keep reduce/reconciliation workflows off

## Trusted runtime modes

### `local`
- Compiles vendored `nautilus_core/` from source locally
- Intended for developers and validation
- Trusted for managed reduce/reconciliation

### `release-wheel`
- Installs CI-built wheels produced from this repo's vendored NT core
- Intended for GHCR release images and standard production deployments
- Trusted for managed reduce/reconciliation

### `vendor`
- Installs upstream vendor package directly
- Emergency fallback only
- Managed reduce/reconciliation disabled by design

## Operator checklist

- [ ] For production or shared deployments, use the GHCR runner image built from canonical wheels
- [ ] Do not rely on `vendor` mode for operator reductions or reconciliation healing
- [ ] If falling back to vendor mode, verify the platform exposes reduce/reconciliation as disabled
- [ ] Pin deployments to an explicit version tag, not a floating channel, when reproducibility matters

## Why this is the standard pattern

This mirrors how vendors normally ship infrastructure:

- compile once in CI
- publish immutable binaries
- build runtime images from those binaries
- deploy by pulling signed/published artifacts

That keeps local development flexible while making production deployment
simple, deterministic, and traceable.
