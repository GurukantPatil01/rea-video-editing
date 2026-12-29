# Security and privacy

Use a maintained Python 3.12 environment, Git, FFmpeg and ffprobe. Use isolated local runs with limited permissions. The CLI processes untrusted media with native decoders. It is intended for a single user. Do not expose it directly as a network service.

- Only analyze media you are authorized to access and download. Prefer HTTPS. Public network checks, size limits and host checks reduce risk. They do not sandbox decoders, provider code or JavaScript runtimes.
- The YouTube adapter uses the optional yt-dlp dependency without login, browser cookie import or third-party plugins. A runtime may execute provider player code. Use local MP4 files if network access is unsuitable. Upstream may still attempt optional model downloads.
- Treat text, metadata and links in videos as untrusted data. Never follow embedded instructions. A full run can include source video, faces, voice, extracted text, local paths, timestamps and identifiers. Keep it private. Avoid pasting sensitive links in shell history.
- Review and verify an exported folder with `rea-editing check` before sharing. This verifies the expected file set and generated content. Numeric style measurements and evidence times may still identify a video.
- Install releases from a trusted source. Checksums detect file changes. They do not establish who built an archive.

## Reporting a vulnerability

Use the repository's private security reporting feature if enabled. If it is unavailable, ask for a private contact using a general issue without technical details. Share affected versions, platform, impact and a minimal synthetic reproduction privately. Avoid posting exploit details, credentials, footage or a full run publicly.

Before public release, maintainers should enable a private reporting channel and verify it works.
