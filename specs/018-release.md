# Releases that can be checked

## What
When the owner pushes a tag such as `v1.0.0`, a workflow builds the demo image, the source archive and the plugin archive, and publishes them. Each comes with a list of its parts (a CycloneDX SBOM) and a signed statement of where it was built. Anyone can check them with `gh attestation verify`.

## Constraints
- Only a pushed `v*` tag starts it, and only when its commit is already on `main`. No agent pushes a tag.
- Four jobs, each with the least it needs: `build` only reads, `push-image` can write packages, `attest` can sign, `publish` can write the release.
- The only credential is the workflow's own token. Values from the event reach a script through its environment, never by being pasted into it.
- Network writes are tried 3 times. Running a failed release again completes it.
- The repository must be public, because GitHub signs only for public repositories on this plan.

## Acceptance checks
1. The trigger, the job permissions and the order of the jobs are as above.
2. The commit is checked against `main` before anything is built.
3. Each of the three artifacts has a statement of origin and an SBOM.
4. No script contains a `${{ }}` expression, and every action is pinned by SHA.
5. The archives take the version of the tag and of `plugin.json`, and `CHANGELOG.md` has an entry for the app's current version.
6. A tag that differs from the version in `pyproject.toml`, or that has no entry in `CHANGELOG.md`, stops the release before anything is built. `v1.2.0-rc.1` belongs to 1.2.0.
