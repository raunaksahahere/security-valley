# Homebrew Tap for Security Valley

This is the official Homebrew tap for [Security Valley](https://thevirtualvalley.com), the AI-powered penetration testing CLI.

## Installation

```bash
# Add the tap
brew tap thevirtualvalley/securityvalley

# Install Security Valley
brew install securityvalley
```

## Usage

After installation, authenticate and start scanning:

```bash
# Login (opens browser for OAuth)
securityvalley login

# Check your account
securityvalley whoami

# Start a security scan
securityvalley scan --target https://your-app.com

# View usage/quota
securityvalley status
```

## Upgrading

```bash
brew update
brew upgrade securityvalley
```

## Uninstalling

```bash
brew uninstall securityvalley
brew untap thevirtualvalley/securityvalley
```

## Requirements

- macOS 11+ or Linux
- Python 3.11+ (installed automatically by Homebrew)

## Troubleshooting

### Authentication Issues

If you have trouble logging in:

```bash
# Clear stored credentials
rm -rf ~/.securityvalley/credentials.json

# Try logging in again
securityvalley login
```

### Port Already in Use

The login flow uses port 54321 for the OAuth callback. If this port is in use:

```bash
# Find what's using the port
lsof -i :54321

# Kill the process if needed
kill -9 <PID>
```

## Support

- GitHub Issues: https://github.com/thevirtualvalley/securityvalley/issues
- Documentation: https://docs.thevirtualvalley.com
- Website: https://thevirtualvalley.com
