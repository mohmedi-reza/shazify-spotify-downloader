# Homebrew Cask for Shazify
# Install:
#   brew tap mohmedi-reza/shazify https://github.com/mohmedi-reza/shazify-spotify-downloader
#   brew install --cask mohmedi-reza/shazify/shazify

cask "shazify" do
  arch intel: "-Intel"

  version "2.11.0"
  # both shas are recomputed and rewritten by the release workflow
  sha256 arm:   "e8b509d84aae1675336c09c2711461d396da0b5bc3b59d027705822c15ab62fd",
         intel: "fd714eb93f3046a801daf43cbf714df8965e9bd27759fec7f3bbd5a936fdb2d3"

  url "https://github.com/mohmedi-reza/shazify-spotify-downloader/releases/download/v#{version}/Shazify-macOS#{arch}.zip"
  name "Shazify"
  desc "Download Spotify playlists to local MP3s with artwork and tags"
  homepage "https://github.com/mohmedi-reza/shazify-spotify-downloader"

  depends_on :macos

  app "Shazify.app"
  # headless CLI: the app binary dispatches on argv, so one symlink gives
  # `shazify download/info/status/config/doctor` on PATH
  binary "#{appdir}/Shazify.app/Contents/MacOS/Shazify", target: "shazify"

  # App is ad-hoc signed (no paid Apple cert); brew already SHA256-verified
  # the archive, so strip quarantine to make first launch just work.
  # {{appdir}} is expanded by brew at install time (step args are literal
  # otherwise), so this follows a custom --appdir instead of assuming /Applications.
  postflight_steps do
    run "/usr/bin/xattr",
        args:         ["-r", "-d", "com.apple.quarantine", "{{appdir}}/Shazify.app"],
        must_succeed: false
  end

  uninstall quit: "com.mohmedi.reza.shazify"

  zap trash: [
    "~/Library/Application Support/Shazify",
    "~/Library/Caches/com.mohmedi.reza.shazify",
    "~/Library/Preferences/com.mohmedi.reza.shazify.plist",
  ]

  caveats <<~EOS
    FFmpeg is bundled with the app - no separate installation needed.

    Headless CLI: `shazify --help` (same engine and settings as the app).

    Transparency note: Shazify is ad-hoc signed, not notarized (notarization
    requires a paid Apple Developer membership; this is an unfunded student
    project). The install step above already removed macOS quarantine, so
    the app opens normally. Verify the build's provenance any time with:
      gh attestation verify Shazify-macOS#{arch}.zip --repo mohmedi-reza/shazify-spotify-downloader

    Educational use only. Ensure compliance with copyright laws.
  EOS
end
