# LIA

LIA is a voice-controlled desktop assistant for Linux, created by Yuri Vernek. It listens for **“Hey, Lia”**, transcribes speech, responds through a conversational AI, and can perform supported desktop tasks. A Dynamic Island-style panel and an animated desktop background provide visual feedback while LIA listens and responds.

The project is written primarily in Python, with a Qt/C++ desktop background and desktop-specific integration for KDE Plasma and GNOME.

## Features

- **Voice interaction:** local wake-word detection and offline speech synthesis, with speech recognition and conversational AI provided by Groq.
- **Desktop controls:** open installed applications, manage files in approved folders, and run supported shell commands. Actions that can change the system require confirmation.
- **Web and information tools:** web search, weather forecasts, news headlines, calendar queries, and reminders.
- **Background tasks:** run multi-step tasks while returning to wake-word listening, with progress and results surfaced in the interface.
- **Personal memory:** save, retrieve, correct, and delete facts; choose automatic, confirmation-based, or manual memory handling.
- **Desktop interface:** a top-anchored Dynamic Island-style panel with contextual previews, text input, and confirmations, plus an animated, voice-reactive desktop background.
- **Account connections:** configure and authorize Google and Microsoft services from the Connections tab. LIA can query authorized Gmail, Google Calendar, Classroom, and Drive content and send Gmail messages with confirmation; Microsoft connections remain authorization checks only.

## How it works

| Component | Implementation | Purpose |
| --- | --- | --- |
| Assistant core | Python (`jarvisb.py`) | Coordinates wake word, audio, conversations, tools, reminders, and background tasks |
| Conversation and speech recognition | Groq API | GPT-OSS conversation and Whisper transcription |
| Wake word and speech output | openWakeWord and Piper, running locally | Detects “Hey, Lia” and speaks responses offline |
| Dynamic Island | QML, Qt layer-shell on Plasma Wayland, and a Python fallback | Contextual previews, text input, confirmations, and status |
| Desktop background | C++, Qt 6, QML, and LayerShellQt | Animated desktop scene and information widgets on KDE |
| Desktop integration | KWin script or GNOME Shell extension | Positions the panel and integrates the desktop experience |
| Local communication | UNIX socket and D-Bus | Sends events between the core and desktop interface |

LIA currently requires an internet connection, a Groq API key for its language model and speech recognition, and a Tavily API key for web search. Wake-word detection and text-to-speech run locally after setup.

## Requirements

- 64-bit x86 (`x86_64`) Linux
- A graphical Linux desktop. The full desktop background is supported on **KDE Plasma 6** and **GNOME Shell 49–51** under Wayland; older GNOME versions and X11 use the floating pop-up interface
- Microphone, speakers, and an internet connection
- A Groq API key

The installer has package lists for Arch Linux, Fedora, Debian 13, and Ubuntu 26.04. Other distributions may work, but their system dependencies must be installed manually. The basic installation and pop-up response were also verified on Ubuntu 20.04 GNOME under X11; not every feature was tested on that older system. KDE Plasma is the established desktop integration; GNOME's animated desktop integration requires a supported GNOME version.

## Installation

Clone the repository and run the installer as your regular desktop user:

```bash
git clone https://github.com/yurivernek-hub/lia.git
cd lia
bash install.sh
```

The installer installs system dependencies, creates a Python 3.11 virtual environment, installs the packages in [`requirements.txt`](requirements.txt), downloads the wake-word and Piper voice assets, and prepares the desktop integration. KDE builds the Qt background; GNOME installs the LIA Desktop extension. The initial setup downloads several hundred megabytes and may ask for your password to install system packages.

Start LIA from the same graphical desktop session:

```bash
bash run.sh
```

The first installation opens **LIA Settings → Startup** once when run in a graphical session and prompts for the required API key. Return to settings using **LIA Settings** in the application menu. Open **LiaSense** from the same menu to start the assistant. You can also run `bash run.sh` or `bash run.sh --settings` in the project folder. If LIA is set to start at sign-in but has no key, it opens the key prompt instead of failing silently.

In **Startup**, use **Configure API key** to add or verify your [Groq API key](https://console.groq.com/keys), and **Configure Tavily key** to save your [Tavily API key](https://app.tavily.com/home). Both keys are stored in `~/.config/jarvisb/env` with owner-only permissions. You can also provide `GROQ_API_KEY` and `TAVILY_API_KEY` in the user service manager environment. **Start LIA**, **Stop LIA**, and **View logs** control the user service. **Start LIA when I sign in** applies to future graphical logins and defaults to off on new installations. The installer preserves sign-in startup when it recognizes an enabled legacy Jarvis B entry.

The island shows contextual cards for weather, Gmail drafts, calendar, news, tasks, media, volume, and system status. Timers remain visible while running or paused and can be collapsed to a compact countdown. Timers run in the LIA process and stop when the service restarts. Media controls use `playerctl`; volume controls use `pactl`. Reconnect Gmail, Classroom, and Drive in Settings if an older grant lacks the expanded permissions.

After updating the repository, rerun `bash install.sh` to refresh dependencies and rebuild desktop components. If system packages are already installed, use `bash install.sh --skip-system`.

### Open settings

Run the settings panel without starting the assistant:

```bash
bash run.sh --settings
```

### GNOME notes

The installer installs the **LIA Desktop** extension for the current user. If GNOME does not load it immediately, log out and back in, then check that the extension is enabled in the Extensions app. The KDE calendar integration uses KDE's Akonadi calendar service; it is not available through GNOME's system calendar.

## Configuration and data

On first launch, LIA copies [`settings.example.json`](settings.example.json) to `~/.config/jarvisb/settings.json`. Edit that private copy or use the settings panel. Available settings include:

- User name, preferred form of address, and assistant name
- Conversation tone, detail, humor, initiative, and additional style notes
- Memory mode (`auto`, `ask`, or `manual`)
- Weather city, news region, speech recognition language, and interface accent color

The settings panel also has a Memory tab for reviewing, correcting, and deleting saved memories. Identity and style settings are reloaded during use; changes to the wake phrase are not supported because it is tied to the trained wake-word model.

Private application data is stored under `~/.config/jarvisb/`:

| File or directory | Contents |
| --- | --- |
| `settings.json` | User and assistant preferences |
| `memories.json` | Personal memory records |
| `profile.json` | Learned profile fields |
| `env` | Groq and Tavily API keys, when entered in the app |
| `oauth/` | Google and Microsoft client configuration and local authorization grants |

The application imports legacy project-local memory and profile JSON files when the corresponding private files do not exist. It leaves those originals in place. LIA's default file workspace is `~/jarvisb_workspace`; file tools are restricted to that workspace and selected standard user folders.

### Personal memory

Memory handling can be configured in Settings:

- `auto`: analyze conversation for durable personal facts and save suitable suggestions.
- `ask`: present suggestions for confirmation.
- `manual`: do not analyze conversations automatically; explicit memory commands remain available.

You can ask LIA to remember a fact, list memories, correct a numbered memory, or forget a memory. Credentials are not stored as personal memories. Saved facts are used when relevant to a conversation, and deleting or correcting a memory clears the current conversation history to prevent reuse of its old text.

## Google and Microsoft connections

Open **Settings → Connections** to manage individual service connections. Provider setup is required before connecting:

- **Google:** Create an OAuth client with the **Desktop app** type in [Google Cloud Console](https://console.cloud.google.com/auth/clients), configure the consent screen, enable the APIs you need, and import the client JSON in LIA. Add your account as a test user if the consent screen is in testing.
- **Microsoft:** Register an application in [Microsoft Entra](https://entra.microsoft.com/), enable the **Mobile and desktop applications** platform with redirect URI `http://localhost`, and enter the application (client) ID in LIA. Configure delegated Microsoft Graph permissions for the services you plan to authorize.

Connect and approve each service individually. Google and Microsoft grants are stored locally with owner-only file permissions. The Connections tab can test authorization and remove LIA's local grant. Removing a local grant does not revoke consent from the provider account; revoke that separately in Google or Microsoft account settings.

Available connection entries include Gmail, Google Calendar, Classroom, Drive, Outlook, Outlook Calendar, and OneDrive. LIA's `consultar_google` tool reads full Gmail message text, upcoming primary-calendar events, Classroom course descriptions, assignments and announcements, and readable Google Docs, Sheets, and text files from Drive. Linked Drive documents in Classroom can also be read. It fetches a small page on demand and does not mirror the whole Google account or run a background sync. Binary formats such as PDFs are not text-extracted. Results included in an answer are sent to Groq for response generation. Gmail sending uses the separate `gmail.send` scope and requires confirmation of the recipient and exact message for each email. Calendar queries through `consultar_calendarios` also use calendars exposed by KDE Akonadi.

## Voice assets and licensing

The installer downloads a Piper English voice model and its configuration to `${XDG_DATA_HOME:-~/.local/share}/lia/voices`. Speech synthesis uses these files offline. The voice model has its own license; review the included model card before redistributing it. To use another Piper voice, set `LIA_PIPER_MODEL` to the absolute path of its `.onnx` model and keep the matching `.onnx.json` file beside it.

## Project layout

```text
.
├── jarvisb.py              # Main assistant process
├── config.py               # Runtime defaults and environment setup
├── llm.py                  # Groq conversation and response handling
├── stt.py                  # Groq Whisper speech recognition
├── speech.py               # Piper text-to-speech
├── microphone.py           # Audio capture and speech activity detection
├── tools.py                # Assistant tools and file/command safeguards
├── tool_flow.py            # Tool execution and confirmation flow
├── task.py                 # Multi-step task execution
├── background_tasks.py     # Background task manager
├── reminders.py            # Reminders and scheduled announcements
├── personal_memory.py      # Personal memory operations
├── memory_extraction.py    # Memory candidate extraction and checks
├── widgets.py              # Weather and news data/widgets
├── web_search.py           # Groq-powered web search
├── calendar_tools.py       # KDE Akonadi calendar queries
├── interface/              # PySide6 panel, settings, and KWin integration
├── background/             # Qt/C++ animated desktop background
├── gnome/                  # GNOME Shell extension
├── packaging/              # Distribution system package lists
└── tests/                  # Unit tests for memory and settings behavior
```

## Development

The application targets Python 3.11. Runtime dependencies are pinned in [`requirements.txt`](requirements.txt); system dependencies and desktop build steps are handled by [`install.sh`](install.sh) and [`packaging/system-packages.sh`](packaging/system-packages.sh).

Run the local test suite with:

```bash
python -m unittest discover -s tests
```

The speaker-attribution memory evaluation can optionally call the configured Groq model and use API quota:

```bash
LIA_LIVE_MEMORY_TESTS=1 python -m unittest discover -s tests -p test_memory_semantics.py
```

## Example requests

- “Hey, Lia, open Firefox.”
- “What's the weather like today?”
- “Search the web for the latest Linux news.”
- “Create a file called notes.txt with my shopping list.”
- “Remind me to call Alex in 30 minutes.”
- “Remember that I play the cello.”
