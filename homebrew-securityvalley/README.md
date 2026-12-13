# Homebrew Tap for Security Valley

This is the Homebrew tap for the [Security Valley](https://github.com/raunaksahahere/security-valley) CLI, the AI pentesting CLI that remembers every assessment.

## No install: use your coding agent

Most people do not need this tap. Security Valley is also an MCP server, so Claude Code, Cursor, VS Code, Codex and other MCP clients can use it directly:

```bash
claude mcp add --transport http security-valley https://security-valley-showcase.onrender.com/mcp
```

Then sign in when your agent asks. The **Connect agent** button on [security-valley.vercel.app](https://security-valley.vercel.app) has the steps for every agent. The CLI and the MCP server share the same memory.

## Installation

```bash
# Add the tap
brew tap thevirtualvalley/securityvalley

# Install Security Valley
brew install securityvalley
```

## Usage

After installation, sign in and start scanning:

```bash
# Sign in (opens Clerk in the browser)
securityvalley login

# Check your account
securityvalley whoami

# Start a security scan
securityvalley scan --target https://your-app.com

# Check the sign-in and list your assets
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
- Python 3.12+ (installed automatically by Homebrew)

## Troubleshooting

### Authentication Issues

If you have trouble logging in:

```bash
# Clear stored credentials
securityvalley logout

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

- GitHub Issues: https://github.com/raunaksahahere/security-valley/issues
- Documentation: https://github.com/raunaksahahere/security-valley#readme
- Website: https://security-valley.vercel.app
