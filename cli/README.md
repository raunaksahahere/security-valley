<p align="center">
  <a href="#">
    <img src=".github/logo.png" width="150" alt="Security Valley Logo">
  </a>
</p>

<h1 align="center">Security Valley</h1>

<h2 align="center">AI Hackers to secure your Apps</h2>

<p align="center">by <a href="https://thevirtualvalley.com">TheVirtualValley</a></p>

<div align="center">

[![Python](https://img.shields.io/pypi/pyversions/securityvalley-cli?color=3776AB)](https://pypi.org/project/securityvalley-cli/)
[![PyPI](https://img.shields.io/pypi/v/securityvalley-cli?color=10b981)](https://pypi.org/project/securityvalley-cli/)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)

[![GitHub Stars](https://img.shields.io/github/stars/thevirtualvalley/securityvalley)](https://github.com/thevirtualvalley/securityvalley)

</div>

<br>

<div align="center">
  <img src=".github/screenshot.png" alt="Security Valley Demo" width="800" style="border-radius: 16px;">
</div>

<br>

> [!TIP]
> **New!** Security Valley now integrates seamlessly with GitHub Actions and CI/CD pipelines. Automatically scan for vulnerabilities on every pull request and block insecure code before it reaches production!

---

## 🦉 Security Valley Overview

Security Valley are autonomous AI agents that act just like real hackers - they run your code dynamically, find vulnerabilities, and validate them through actual proof-of-concepts. Built for developers and security teams who need fast, accurate security testing without the overhead of manual pentesting or the false positives of static analysis tools.

**Key Capabilities:**

- 🔧 **Full hacker toolkit** out of the box
- 🤝 **Teams of agents** that collaborate and scale
- ✅ **Real validation** with PoCs, not false positives
- 💻 **Developer‑first** CLI with actionable reports
- 🔄 **Auto‑fix & reporting** to accelerate remediation


## 🎯 Use Cases

- **Application Security Testing** - Detect and validate critical vulnerabilities in your applications
- **Rapid Penetration Testing** - Get penetration tests done in hours, not weeks, with compliance reports
- **Bug Bounty Automation** - Automate bug bounty research and generate PoCs for faster reporting
- **CI/CD Integration** - Run tests in CI/CD to block vulnerabilities before reaching production

---

## 🚀 Quick Start

**Prerequisites:**
- Docker (running)
- Python 3.12+
- An LLM provider key (e.g. [get OpenAI API key](https://platform.openai.com/api-keys) or use a local LLM)

### Installation & First Scan

```bash
# Install Security Valley
pipx install securityvalley-cli

# Configure your AI provider
export SECURITYVALLEY_LLM="openai/gpt-5"
export LLM_API_KEY="your-api-key"

# Run your first security assessment
securityvalley --target ~/Documents/your-app
```

> [!NOTE]
> First run automatically pulls the sandbox Docker image (`ghcr.io/usestrix/strix-sandbox`). Results are saved to `securityvalley_runs/<run-name>`

---

## ✨ Features

### 🛠️ Agentic Security Tools

Security Valley agents come equipped with a comprehensive security testing toolkit:

- **Full HTTP Proxy** - Full request/response manipulation and analysis
- **Browser Automation** - Multi-tab browser for testing of XSS, CSRF, auth flows
- **Terminal Environments** - Interactive shells for command execution and testing
- **Python Runtime** - Custom exploit development and validation
- **Reconnaissance** - Automated OSINT and attack surface mapping
- **Code Analysis** - Static and dynamic analysis capabilities
- **Knowledge Management** - Structured findings and attack documentation

### 🎯 Comprehensive Vulnerability Detection

Security Valley can identify and validate a wide range of security vulnerabilities:

- **Access Control** - IDOR, privilege escalation, auth bypass
- **Injection Attacks** - SQL, NoSQL, command injection
- **Server-Side** - SSRF, XXE, deserialization flaws
- **Client-Side** - XSS, prototype pollution, DOM vulnerabilities
- **Business Logic** - Race conditions, workflow manipulation
- **Authentication** - JWT vulnerabilities, session management
- **Infrastructure** - Misconfigurations, exposed services

### 🕸️ Graph of Agents

Advanced multi-agent orchestration for comprehensive security testing:

- **Distributed Workflows** - Specialized agents for different attacks and assets
- **Scalable Testing** - Parallel execution for fast comprehensive coverage
- **Dynamic Coordination** - Agents collaborate and share discoveries

---

## 💻 Usage Examples

### Basic Usage

```bash
# Scan a local codebase
securityvalley --target ~/Documents/your-app

# Security review of a GitHub repository
securityvalley --target https://github.com/org/repo

# Black-box web application assessment
securityvalley --target https://your-app.com
```

### Advanced Testing Scenarios

```bash
# Grey-box authenticated testing
securityvalley --target https://your-app.com --instruction "Perform authenticated testing using credentials: user:pass"

# Multi-target testing (source code + deployed app)
securityvalley -t https://github.com/org/app -t https://your-app.com

# Focused testing with custom instructions
securityvalley --target api.your-app.com --instruction "Focus on business logic flaws and IDOR vulnerabilities"
```

### 🤖 Headless Mode

Run Security Valley programmatically without interactive UI using the `-n/--non-interactive` flag—perfect for servers and automated jobs. The CLI prints real-time vulnerability findings, and the final report before exiting. Exits with non-zero code when vulnerabilities are found.

```bash
securityvalley -n --target https://your-app.com
```

### 🔄 CI/CD (GitHub Actions)

Security Valley can be added to your pipeline to run a security test on pull requests with a lightweight GitHub Actions workflow:

```yaml
name: securityvalley-penetration-test

on:
  pull_request:

jobs:
  security-scan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: Install Security Valley
        run: pipx install securityvalley-cli

      - name: Run Security Valley
        env:
          SECURITYVALLEY_LLM: ${{ secrets.SECURITYVALLEY_LLM }}
          LLM_API_KEY: ${{ secrets.LLM_API_KEY }}

        run: securityvalley -n -t ./
```

### ⚙️ Configuration

```bash
export SECURITYVALLEY_LLM="openai/gpt-5"
export LLM_API_KEY="your-api-key"

# Optional
export LLM_API_BASE="your-api-base-url"  # if using a local model, e.g. Ollama, LMStudio
export PERPLEXITY_API_KEY="your-api-key"  # for search capabilities
```

[OpenAI's GPT-5](https://openai.com/api/) (`openai/gpt-5`) and [Anthropic's Claude Sonnet 4.5](https://claude.com/platform/api) (`anthropic/claude-sonnet-4-5`) are the recommended models for best results with Security Valley. We also support many [other options](https://docs.litellm.ai/docs/providers), including cloud and local models, though their performance and reliability may vary.

## 🤝 Contributing

We welcome contributions from the community! There are several ways to contribute:

### Code Contributions
See our [Contributing Guide](CONTRIBUTING.md) for details on:
- Setting up your development environment
- Running tests and quality checks
- Submitting pull requests
- Code style guidelines


### Prompt Modules Collection
Help expand our collection of specialized prompt modules for AI agents:
- Advanced testing techniques for vulnerabilities, frameworks, and technologies
- See [Prompt Modules Documentation](securityvalley/prompts/README.md) for guidelines
- Submit via [pull requests](https://github.com/thevirtualvalley/securityvalley/pulls) or [issues](https://github.com/thevirtualvalley/securityvalley/issues)

## 👥 Join Our Community

Have questions? Found a bug? Want to contribute?

## 🌟 Support the Project

**Love Security Valley?** Give us a ⭐ on GitHub!

> [!WARNING]
> Only test apps you own or have permission to test. You are responsible for using Security Valley ethically and legally.

</div>
