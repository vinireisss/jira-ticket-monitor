#!/bin/bash
# ═══════════════════════════════════════════════════════════════
#     🎫 JIRA TICKET MONITOR - BUILD APP
#     Creates a distributable .app bundle
# ═══════════════════════════════════════════════════════════════

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_NAME="Jira Ticket Monitor"
VERSION="1.0.0"
OUTPUT_DIR="${SCRIPT_DIR}/dist"
APP_PATH="${OUTPUT_DIR}/${APP_NAME}.app"

echo "🔨 Building ${APP_NAME} v${VERSION}..."
echo ""

# Clean previous builds
rm -rf "${OUTPUT_DIR}"
mkdir -p "${OUTPUT_DIR}"

# Create .app bundle structure
echo "📁 Creating app bundle structure..."
mkdir -p "${APP_PATH}/Contents/MacOS"
mkdir -p "${APP_PATH}/Contents/Resources"

# Create Info.plist
echo "📝 Creating Info.plist..."
cat > "${APP_PATH}/Contents/Info.plist" << 'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key>
    <string>Jira Ticket Monitor</string>
    <key>CFBundleDisplayName</key>
    <string>Jira Ticket Monitor</string>
    <key>CFBundleIdentifier</key>
    <string>com.jira.ticket-monitor</string>
    <key>CFBundleVersion</key>
    <string>1.0.0</string>
    <key>CFBundleShortVersionString</key>
    <string>1.0.0</string>
    <key>CFBundleExecutable</key>
    <string>run</string>
    <key>CFBundleIconFile</key>
    <string>AppIcon</string>
    <key>LSMinimumSystemVersion</key>
    <string>10.13</string>
    <key>LSUIElement</key>
    <true/>
    <key>NSHighResolutionCapable</key>
    <true/>
    <key>NSHumanReadableCopyright</key>
    <string>© 2025</string>
</dict>
</plist>
PLIST

# Copy Python files to Resources
echo "📋 Copying Python files..."
cp "${SCRIPT_DIR}/monitor.py" "${APP_PATH}/Contents/Resources/"
cp "${SCRIPT_DIR}/requirements.txt" "${APP_PATH}/Contents/Resources/"

# Copy pre-built venv (for instant startup)
echo "📦 Copying Python environment (this makes startup instant)..."
if [ -d "${SCRIPT_DIR}/venv" ]; then
    cp -R "${SCRIPT_DIR}/venv" "${APP_PATH}/Contents/Resources/venv"
    echo "   ✅ Environment bundled"
else
    echo "   ⚠️ No venv found - app will need to install deps on first run"
fi

# Create the launcher script
echo "🚀 Creating launcher..."
cat > "${APP_PATH}/Contents/MacOS/run" << 'LAUNCHER'
#!/bin/bash

# ═══════════════════════════════════════════════════════════════
#     🎫 JIRA TICKET MONITOR - INSTANT LAUNCHER
# ═══════════════════════════════════════════════════════════════

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
RESOURCES_DIR="${SCRIPT_DIR}/../Resources"
BUNDLED_VENV="${RESOURCES_DIR}/venv"
APP_SUPPORT="${HOME}/Library/Application Support/JiraTicketMonitor"
LOG_FILE="${APP_SUPPORT}/monitor.log"

mkdir -p "${APP_SUPPORT}"

log() {
    echo "$(date '+%Y-%m-%d %H:%M:%S'): $1" >> "$LOG_FILE"
}

log "Starting Jira Ticket Monitor"
cd "$RESOURCES_DIR"

# Use bundled venv if available (instant start)
if [ -d "${BUNDLED_VENV}" ]; then
    source "${BUNDLED_VENV}/bin/activate" 2>/dev/null
    log "Using bundled environment"
    exec python "${RESOURCES_DIR}/monitor.py" 2>> "$LOG_FILE"
fi

# Fallback: need Python 3
if ! command -v python3 &> /dev/null; then
    osascript -e 'display alert "Python 3 Necessário" message "Instale o Python 3 para usar este app." as warning'
    open "https://www.python.org/downloads/"
    exit 0
fi

# Fallback: run directly (may fail if deps not installed)
log "Running with system Python"
exec python3 "${RESOURCES_DIR}/monitor.py" 2>> "$LOG_FILE"
LAUNCHER

chmod +x "${APP_PATH}/Contents/MacOS/run"

# Copy or create app icon
echo "🎨 Setting up app icon..."

if [ -f "${SCRIPT_DIR}/AppIcon.icns" ]; then
    cp "${SCRIPT_DIR}/AppIcon.icns" "${APP_PATH}/Contents/Resources/AppIcon.icns"
    echo "   ✅ Icon copied from AppIcon.icns"
else
    echo "   ⚠️ AppIcon.icns not found, icon will be default"
fi

# Create DMG (optional)
echo "💿 Creating DMG..."
DMG_PATH="${OUTPUT_DIR}/${APP_NAME}-v${VERSION}.dmg"

# Create a temporary directory for DMG contents
DMG_TEMP="${OUTPUT_DIR}/dmg_temp"
mkdir -p "${DMG_TEMP}"
cp -R "${APP_PATH}" "${DMG_TEMP}/"

# Create a symlink to Applications
ln -s /Applications "${DMG_TEMP}/Applications"

# Create README
cat > "${DMG_TEMP}/LEIA-ME.txt" << 'README'
═══════════════════════════════════════════════════════════════
     🎫 JIRA TICKET MONITOR
═══════════════════════════════════════════════════════════════

COMO INSTALAR:

1. Arraste "Jira Ticket Monitor" para a pasta "Applications"

2. Abra o app (primeira vez pode precisar clicar com botão 
   direito → Abrir)

3. Na primeira execução, preencha seus dados:
   • URL do Jira
   • Seu email
   • API Token

4. Pronto! O ícone 🎫 aparecerá na menu bar.


COMO GERAR API TOKEN:

1. Acesse: https://id.atlassian.com/manage/api-tokens
2. Clique em "Create API token"
3. Copie o token gerado


SUPORTE:

Logs em: ~/Library/Application Support/JiraTicketMonitor/

═══════════════════════════════════════════════════════════════
README

# Create DMG
hdiutil create -volname "${APP_NAME}" -srcfolder "${DMG_TEMP}" -ov -format UDZO "${DMG_PATH}" 2>/dev/null || {
    echo "⚠️  Could not create DMG (hdiutil not available or error)"
    # Just zip it instead
    cd "${OUTPUT_DIR}"
    zip -r "${APP_NAME}-v${VERSION}.zip" "${APP_NAME}.app"
    echo "📦 Created ZIP instead: ${APP_NAME}-v${VERSION}.zip"
}

# Cleanup
rm -rf "${DMG_TEMP}"

echo ""
echo "✅ Build complete!"
echo ""
echo "📦 Output:"
ls -la "${OUTPUT_DIR}/"
echo ""
echo "🚀 To install:"
echo "   1. Open the DMG (or unzip)"
echo "   2. Drag 'Jira Ticket Monitor' to Applications"
echo "   3. Open the app"
echo ""

