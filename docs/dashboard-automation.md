# Repository dashboard automation

The workflow refreshes the profile README daily and can also be started manually. It publishes the names, visibility, languages, and descriptions returned for repositories owned by this account. Private repository code and files are not included.

## Add the read-only token

1. Create a fine-grained personal access token in GitHub settings for the `Haseebraza12` account.
2. Grant access to all repositories whose metadata should appear and select **Metadata: Read-only**.
3. In `Haseebraza12/Haseebraza12`, open **Settings → Secrets and variables → Actions** and add a repository secret named `PROFILE_REPOS_TOKEN`.
4. Open **Actions → Update Repository Dashboard → Run workflow** to publish the first complete directory.

Do not paste the token into the README, source files, or chat. The workflow uses its built-in `GITHUB_TOKEN` only to commit the generated README update.
