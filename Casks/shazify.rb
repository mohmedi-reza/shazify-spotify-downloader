# Homebrew Cask for Shazify
# Install:
#   brew tap mohmedi-reza/shazify https://github.com/mohmedi-reza/shazify-spotify-downloader
#   brew install --cask mohmedi-reza/shazify/shazify

cask "shazify" do
  arch intel: "-Intel"

  version "2.9.0"
  # both shas are recomputed and rewritten by the release workflow
  sha256 arm:   "4fe83da5c021defdc34fa440d24fff0b849085bc36ec819349e3690240f3d16c",
         intel: "24b6c966b86a14ca35f726f0634f3a752af62dca34f8a50b4883ed9da4757c28"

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
