---
name: release-check
description: Use before a person pushes a release tag, and again after the release. Checks that the main branch is green, the versions and changelog agree and the commit is on main, then that every published file can be verified.
---

# Release check

Input: the tag, such as `v1.2.0`, and the commit it will point at (default `origin/main`). Ask if the tag is missing.

This is a checklist for a person. Run only the commands below, which look and change nothing. Show each result, and tick an item only when its result proves it. If one fails, stop and say which and why.

Read `<owner/repo>` from the git remote, and the release workflow in `.github/workflows/` to see which files it publishes. Leave out what does not apply to the repo, and say that you did.

## Before the tag

- [ ] The main branch is green for this commit. After `git fetch origin main`, compare `git rev-parse <commit>` with `gh run list --repo <owner/repo> --branch main --limit 5 --json headSha,workflowName,status,conclusion`.
- [ ] The commit is on the main branch: `git merge-base --is-ancestor <commit> origin/main` exits 0.
- [ ] The project's version equals the tag without its `v`. A preview tag such as `v1.2.0-rc.1` may belong to 1.2.0: follow what the release workflow accepts. Read it from the commit, not from the working tree: `git show <commit>:<version file>`.
- [ ] The changelog has an entry for that version, and it lists what changed: `git show <commit>:CHANGELOG.md`.
- [ ] Anything released with it, such as a plugin with its own version, agrees with the changelog too.
- [ ] The repository is public, if the release is signed: `gh repo view <owner/repo> --json visibility`. GitHub signs for private repositories only on an Enterprise plan.
- [ ] Known gaps are written down. Read the limits in the README and ask the user whether they are still true.

When every item is ticked, say so. The person creates and pushes the tag.

## After the release

- [ ] The release workflow is green: `gh run list --repo <owner/repo> --limit 5 --json workflowName,headBranch,status,conclusion`.
- [ ] A new container package is private at first. Ask the person to make it public if it should be.
- [ ] Everything that the workflow signs can be verified. List the subjects of its attestation steps, usually the archives and an image. Download the files into a new empty folder with `gh release download <tag> --repo <owner/repo> --dir <folder>`, then run `gh attestation verify <archive> --repo <owner/repo>` for each archive, and `gh attestation verify oci://<image>:<tag> --repo <owner/repo>` for the image.
- [ ] Their parts lists are signed too, if the workflow does that: the same commands, on the same archives and image, with `--predicate-type https://cyclonedx.org/bom`. A parts list that is published as its own file, such as `<name>.cdx.json`, usually has no signature itself, so do not verify that file.

## Rules

- Never create or push a tag, never create, edit or delete a release, and never start a workflow.
- Never change who can see the repository or a package. Say what to change, and let the person do it.
- Never commit or push.
