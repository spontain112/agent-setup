## OKF knowledge bundle

An OKF bundle is a directory whose root `index.md` frontmatter has `okf_version`, usually `knowledge/`. When the project contains one:

- Question about how the project or system works: answer from the bundle with the `okf-consume` skill.
- A change alters a fact the bundle records: update the affected concept with the `okf-generate` skill; finished when its validator passes with `--strict`.
- Create a bundle only when the user asks for one.
