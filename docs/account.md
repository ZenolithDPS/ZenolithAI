# ZenolithAI account

Zenolith's backend, scheduler, and frontend server run as a dedicated standard Windows user named **ZenolithAI**. That account is not an administrator and it does not share your desktop session. Windows services and startup tasks running as another user cannot reliably click, speak, or use the microphone in your logged-in session, so a small tray companion runs as you.

| What | Where it lives |
|---|---|
| Windows profile | `C:\Users\ZenolithAI` |
| Database, logs, app data | `C:\Users\ZenolithAI\AppData\Local\ZenolithAI` |
| Browser profile | `C:\Users\ZenolithAI\AppData\Local\ZenolithAI\browser-profile` |
| API token | `C:\ProgramData\ZenolithAI\api.token` |
| Environment variables | Set only inside the scheduled tasks, not in your user environment |
| Backend task | `\ZenolithAI\Backend`, at startup, limited privileges, background |
| Scheduler task | `\ZenolithAI\Scheduler`, at startup, limited privileges, background |
| Frontend task | `\ZenolithAI\Frontend`, at startup, limited privileges, background |
| Tray task | `\ZenolithAI\Tray`, at your logon, in the session you already have |

Backend, scheduler, and frontend are scheduled tasks for the ZenolithAI account. Each one uses a password logon and least privilege, and each runs whether that account is logged on or not. They start at boot in the background. Your administrator desktop stays signed in, unlocked, and on the same session. The installer grants ZenolithAI "Log on as a batch job" so those tasks can start, and it leaves your session where it is.

The tray companion is the only piece that runs in your desktop session. It starts when you log on, and it shows notifications, launches approved apps, and uses the microphone and speakers. It talks to the backend only on `127.0.0.1` with the bearer token. The browser never receives that token; the local UI proxy adds it.

Sensitive and elevated launches wait for your confirmation, stay on the allowlist, and are written to the action log. The ZenolithAI account cannot approve them for you.

Approved folders are listed in `approved-folders.txt` under the Zenolith home. The file tools refuse every other path. Installing does not grant the account extra NTFS rights until a folder is listed there. A standard user is still a member of Users, so Windows itself still allows ordinary Users-group access. Zenolith's own tools do not use that access outside the approved list.

Software cannot turn on a PC that is fully shut down. Wake-on-LAN and BIOS RTC wake work only when the hardware and firmware already support them. Zenolith cannot change BIOS settings.

## Install

Open PowerShell with Run as administrator, in your own account. The path below works from any folder:

```powershell
powershell -ExecutionPolicy Bypass -File "D:\x141\ZenolithProjects\ZenolithAI\services\account\install.ps1"
```

The script creates ZenolithAI as a standard local user, the same kind of account as yours, with its Windows profile at `C:\Users\ZenolithAI`. It is a member of Users and is kept out of Administrators. That profile is where the account, its background tasks, and Zenolith itself store their files. The script also writes the token, locks the ACLs, grants batch logon, and registers the background tasks plus the tray task. Run it from your own elevated PowerShell. Your session stays on this account. The password is printed once. Task Scheduler keeps it. It is not written into the repository.

## Disable

```powershell
powershell -ExecutionPolicy Bypass -File "D:\x141\ZenolithProjects\ZenolithAI\services\account\disable.ps1"
powershell -ExecutionPolicy Bypass -File "D:\x141\ZenolithProjects\ZenolithAI\services\account\disable.ps1" -DeactivateAccount
```

The first command disables the backend, scheduler, frontend, and tray tasks and leaves the account and data in place. The second also deactivates the Windows account.

## Back up

```powershell
powershell -ExecutionPolicy Bypass -File "D:\x141\ZenolithProjects\ZenolithAI\services\account\backup.ps1" -Destination D:\Backups\ZenolithAI
```

The copy includes only `C:\Users\ZenolithAI\AppData\Local\ZenolithAI` and `C:\ProgramData\ZenolithAI`.

## Remove completely

```powershell
powershell -ExecutionPolicy Bypass -File "D:\x141\ZenolithProjects\ZenolithAI\services\account\remove.ps1"
```

Type `ZenolithAI` when asked. The script deletes the backend, scheduler, frontend, and tray tasks, the user, `C:\Users\ZenolithAI`, and `C:\ProgramData\ZenolithAI`. It refuses any other path. Your Windows profile is not part of that list. If files are locked, restart and run the script again.
