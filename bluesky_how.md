# Creating a Bluesky account for Micro Blogger

This guide explains how to create a Bluesky account for this project and what the project needs from it. It is written for a first-time Bluesky user. The steps for testing and for a real character account are the same. Only the account name and the purpose differ.

---

## 1. Before you start

- **A Bluesky account is public.** Every post is visible to anyone on the network. The publishing tests in this project do not post (they use fakes), but the optional manual check in Phase 3 and Phase 5 does publish one real post. Use a dedicated account for that, not your personal one.
- **You need an email address you can read.** Bluesky sends a verification code to it.
- **Choose a handle.** The handle is the account name, for example `micro-test.bsky.social`. It must be unique on Bluesky, so you may need to try a few names.

---

## 2. Create the account

1. Open <https://bsky.app> in a web browser and choose **Sign up** (or **Create account**).
2. Choose the hosting provider. Keep the default, **Bluesky Social**, which uses the service URL `https://bsky.social`.
3. Enter the email address, a password, and a handle.
4. Enter your date of birth.
5. Bluesky sends a verification code to your email. Enter it to finish.
6. Complete the profile if you want (display name, avatar). This is optional for the project.

Keep the email address and password somewhere safe (a password manager). The password is for logging in to the website. The project does not use it.

---

## 3. Create an app password

The project never uses your main password. It uses an **app password**, which can be revoked at any time without changing the main password.

1. Log in to Bluesky in the web app.
2. Open **Settings**, then **Privacy and security**, then **App passwords**.
3. Choose **Add app password**.
4. Enter a name, for example `micro-blogger`.
5. Choose **Create app password**. The password is shown **once**. Copy it now.

The app password looks like `xxxx-xxxx-xxxx-xxxx`. Do not write it into any project file. Keep it in a password manager or in your environment variables (section 4).

To revoke it later, delete it from the same **App passwords** page. Nothing else on the account changes.

---

## 4. Store the credentials in environment variables

The project reads the handle and the app password from environment variables. The names are set in the configuration file (section 5), so you can rename them there.

Default names:

| Variable | Value | Example |
| --- | --- | --- |
| `BLUESKY_HANDLE` | the account handle, without `@` | `micro-test.bsky.social` |
| `BLUESKY_APP_PASSWORD` | the app password from section 3 | `xxxx-xxxx-xxxx-xxxx` |

**Linux or macOS, for the current terminal only** (lost when you close it; add the two lines to `~/.bashrc` or `~/.profile` to keep them):

```bash
export BLUESKY_HANDLE="micro-test.bsky.social"
export BLUESKY_APP_PASSWORD="xxxx-xxxx-xxxx-xxxx"
```

**Windows, for the current PowerShell window only** (lost when you close it):

```powershell
$env:BLUESKY_HANDLE = "micro-test.bsky.social"
$env:BLUESKY_APP_PASSWORD = "xxxx-xxxx-xxxx-xxxx"
```

**Windows, saved for your user account** (open a new terminal after running it):

```powershell
[Environment]::SetEnvironmentVariable("BLUESKY_HANDLE", "micro-test.bsky.social", "User")
[Environment]::SetEnvironmentVariable("BLUESKY_APP_PASSWORD", "xxxx-xxxx-xxxx-xxxx", "User")
```

**Or, a `.env` file in the project root** (the simplest option on your own computer). Copy `.env.example` to `.env` and fill in the two values. The file is git-ignored, so it is never committed. The project reads it when a command starts, and a variable already set in the environment takes precedence over the file.

```text
BLUESKY_HANDLE=micro-test.bsky.social
BLUESKY_APP_PASSWORD=xxxx-xxxx-xxxx-xxxx
```

Do not put these values in `project.yaml`, in any other file in the repository, or in a commit. The automated secrets check (`tests/test_secrets.py`) scans the committed files for this.

---

## 5. What the project needs in `project.yaml`

Each blog project has a `project.yaml` in its folder. These are the entries for Bluesky (the other entries, for the story and the generation, are in the README):

```yaml
schema_version: 2
platform: bluesky                       # must be "bluesky" in Phase 1
characters:
  - id: della
    # name, identity, perspective... (see the README)
    handle_env: "BLUESKY_HANDLE"          # name of the environment variable holding the handle
    app_password_env: "BLUESKY_APP_PASSWORD"  # name of the environment variable holding the app password
    service_url: "https://bsky.social"    # optional; this is the default
publishing:
  origin: "2026-12-10T08:00:00Z"        # required to publish; not required for a dry run
  dry_run: false                        # true: show the posts, publish nothing
verbose: false                          # true: mb-blog writes debug lines, as with -v
```

What each entry means:

| Entry | Required | Purpose |
| --- | --- | --- |
| `platform` | yes | Must be `bluesky`. |
| `characters[].handle_env` | yes | The environment variable that holds the character's handle. |
| `characters[].app_password_env` | yes | The environment variable that holds the app password. |
| `characters[].service_url` | no | The Bluesky service. Leave it out to use `https://bsky.social`. |
| `publishing.origin` | for a publish run | The exact UTC time of the first post. Format: `YYYY-MM-DDTHH:MM:SSZ`. Not needed for a dry run. |
| `publishing.dry_run` | no | `true` shows the posts without publishing them. Same as `--dry-run`. |
| `verbose` | no | `true` makes `mb-blog` write debug lines to the console and `blogger.log`, as if `-v` were given. Default `false`. |

The project never writes these values back to the file.

---

## 6. Check that it works

Once the environment variables are set, run the connection test. It logs in and reads the profile, but posts nothing:

```powershell
uv run mb-blog <path-to-project-folder> --testconn
```

A successful run shows the handle and the service URL of each account, and no password. If a variable is missing, the test names it.

---

## 7. For a real character account

The same steps apply. Change these points:

- Use an email address and a handle that belong to the character or to the publication.
- Create a separate app password for each account, so each one can be revoked on its own.
- In `MM` mode each character needs an account of their own; in `SS` and `SM` mode the characters share one (see the README, "Story modes and characters").
- Give each account its own variable names, for example `BLUESKY_HANDLE_FOR_DELLA` and `BLUESKY_APP_PASSWORD_FOR_DELLA`, and set them in the character's entry of `project.yaml`.
