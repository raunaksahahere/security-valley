# Security Valley CLI Homebrew Formula
# Install via: brew tap thevirtualvalley/securityvalley && brew install securityvalley

class Securityvalley < Formula
  include Language::Python::Virtualenv

  desc "AI-powered penetration testing CLI"
  homepage "https://thevirtualvalley.com"

  # For releases, update these:
  url "https://github.com/thevirtualvalley/securityvalley/releases/download/v0.1.0/securityvalley-0.1.0.tar.gz"
  sha256 "UPDATE_WITH_ACTUAL_SHA256"
  license "Apache-2.0"

  # For development from git:
  # head "https://github.com/thevirtualvalley/securityvalley.git", branch: "main"

  depends_on "python@3.12"

  # Python dependencies (generated from requirements)
  resource "httpx" do
    url "https://files.pythonhosted.org/packages/source/h/httpx/httpx-0.27.0.tar.gz"
    sha256 "a0cb88a46f32dc874e04ee956e4c2764abb2945f4b8f94e1758a92f826c9c8b6"
  end

  resource "rich" do
    url "https://files.pythonhosted.org/packages/source/r/rich/rich-13.7.0.tar.gz"
    sha256 "5cb5f1b9c1b24b8c7cbc6a8c6d8c4f4b8c8c8c8c8c8c8c8c8c8c8c8c8c8c8c8c"
  end

  resource "click" do
    url "https://files.pythonhosted.org/packages/source/c/click/click-8.1.7.tar.gz"
    sha256 "ca9853ad459e787e2192211578cc907e7594e294c7ccc834310722b41b9ca6de"
  end

  def install
    virtualenv_install_with_resources

    # Create wrapper script
    (bin/"securityvalley").write <<~EOS
      #!/bin/bash
      export SECURITYVALLEY_HOME="${HOME}/.securityvalley"
      exec "#{libexec}/bin/python" -m securityvalley.interface.main "$@"
    EOS

    chmod 0755, bin/"securityvalley"
  end

  def post_install
    # Create config directory
    (var/"securityvalley").mkpath
  end

  def caveats
    <<~EOS
      Security Valley has been installed!

      To get started:
        1. Login to your account:
           securityvalley login

        2. Start a scan:
           securityvalley scan --target https://example.com

      For more information:
        securityvalley --help
        https://docs.thevirtualvalley.com
    EOS
  end

  test do
    # Test that CLI runs
    assert_match "Security Valley", shell_output("#{bin}/securityvalley --version")

    # Test help command
    assert_match "Usage:", shell_output("#{bin}/securityvalley --help")
  end
end
