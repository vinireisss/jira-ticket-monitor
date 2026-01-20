#!/usr/bin/env python3
"""
Jira Ticket Monitor - Menu Bar App for macOS
Shows ticket count and details in the menu bar with SLA status indicators.

Features:
- First-run setup wizard
- Editable configuration from menu
- Native macOS experience
"""

import json
import logging
import os
import signal
import subprocess
import sys
import threading
import traceback
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from concurrent.futures import ThreadPoolExecutor

import requests
import rumps
from requests.auth import HTTPBasicAuth

# Hide from Dock and set app identity
from AppKit import NSApplication, NSApplicationActivationPolicyAccessory, NSImage, NSBundle
from Foundation import NSUserNotification, NSUserNotificationCenter, NSUserNotificationDefaultSoundName

app = NSApplication.sharedApplication()
app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)

# Set app icon for notifications
def _get_app_icon():
    """Get the app icon for notifications."""
    try:
        # Try to load from app bundle
        bundle = NSBundle.mainBundle()
        icon_path = bundle.pathForResource_ofType_("AppIcon", "icns")
        if icon_path:
            return NSImage.alloc().initWithContentsOfFile_(icon_path)
        
        # Try from Resources folder
        import sys
        from pathlib import Path
        if '.app' in sys.executable:
            parts = sys.executable.split('.app')
            app_path = parts[0] + '.app'
            icon_file = Path(app_path) / "Contents" / "Resources" / "AppIcon.icns"
            if icon_file.exists():
                return NSImage.alloc().initWithContentsOfFile_(str(icon_file))
    except:
        pass
    return None

APP_ICON = _get_app_icon()

# ============================================================================
# CONSTANTS
# ============================================================================

APP_NAME = "Jira Ticket Monitor"
APP_VERSION = "1.0.0"
BUNDLE_ID = "com.jira.ticket-monitor"

# Config location (in Application Support for proper macOS app)
APP_SUPPORT_DIR = Path.home() / "Library" / "Application Support" / "JiraTicketMonitor"
CONFIG_FILE = APP_SUPPORT_DIR / "config.json"
LOG_FILE = APP_SUPPORT_DIR / "monitor.log"

# SLA thresholds (in milliseconds)
# Aligned with Jira's warning threshold (yellow indicator at 30 min before breach)
SLA_WARNING_THRESHOLD_MS = 30 * 60 * 1000  # 30 minutes

# SLA custom fields to check
SLA_FIELDS = [
    'customfield_10123',  # Time to resolution
    'customfield_10124',  # Time to first response
    'customfield_18752',  # Time to Resolution (TTR)
    'customfield_12878',  # In Progress - Waiting for support
]

# ============================================================================
# LOGGING SETUP
# ============================================================================

def setup_logging():
    """Configure logging."""
    APP_SUPPORT_DIR.mkdir(parents=True, exist_ok=True)
    
    formatter = logging.Formatter(
        '%(asctime)s | %(levelname)-8s | %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    
    file_handler = logging.FileHandler(LOG_FILE, encoding='utf-8')
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)
    
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)
    
    logger = logging.getLogger()
    logger.setLevel(logging.DEBUG)
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    
    return logging.getLogger(__name__)

log = setup_logging()

# ============================================================================
# NATIVE DIALOGS
# ============================================================================

def show_input_dialog(title: str, message: str, default: str = "", hidden: bool = False) -> Optional[str]:
    """Show an input dialog using native macOS."""
    hidden_flag = "with hidden answer" if hidden else ""
    
    # Escape quotes in message
    message = message.replace('"', '\\"').replace('\n', '\\n')
    default = default.replace('"', '\\"')
    
    script = f'''
    set dialogResult to display dialog "{message}" default answer "{default}" with title "{title}" buttons {{"Cancelar", "OK"}} default button "OK" {hidden_flag}
    if button returned of dialogResult is "OK" then
        return text returned of dialogResult
    else
        return "::CANCELLED::"
    end if
    '''
    
    try:
        result = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True
        )
        value = result.stdout.strip()
        if value == "::CANCELLED::" or result.returncode != 0:
            return None
        return value
    except:
        return None


def show_alert(title: str, message: str, alert_type: str = "info"):
    """Show an alert dialog."""
    icon = {"info": "note", "warning": "caution", "error": "stop"}.get(alert_type, "note")
    message = message.replace('"', '\\"').replace('\n', '\\n')
    script = f'display alert "{title}" message "{message}" as {icon}'
    subprocess.run(["osascript", "-e", script], capture_output=True)


def show_yes_no_dialog(title: str, message: str) -> bool:
    """Show a yes/no dialog."""
    message = message.replace('"', '\\"').replace('\n', '\\n')
    script = f'''
    set dialogResult to display dialog "{message}" with title "{title}" buttons {{"Não", "Sim"}} default button "Sim"
    if button returned of dialogResult is "Sim" then
        return "true"
    else
        return "false"
    end if
    '''
    try:
        result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
        return result.stdout.strip() == "true"
    except:
        return False


def send_notification(title: str, message: str, subtitle: str = ""):
    """Send a notification with the app's name and icon."""
    try:
        notification = NSUserNotification.alloc().init()
        notification.setTitle_("Jira Ticket Monitor")  # Always use our app name
        notification.setSubtitle_(title)
        notification.setInformativeText_(message)
        notification.setSoundName_(NSUserNotificationDefaultSoundName)
        
        # Set custom icon if available
        if APP_ICON:
            notification.setContentImage_(APP_ICON)
        
        center = NSUserNotificationCenter.defaultUserNotificationCenter()
        center.deliverNotification_(notification)
    except Exception as e:
        # Fallback to osascript
        log.debug(f"NSUserNotification failed: {e}, using osascript")
        subprocess.run([
            "osascript", "-e",
            f'display notification "{message}" with title "Jira Ticket Monitor" subtitle "{title}"'
        ], capture_output=True)


# ============================================================================
# FIRST-RUN SETUP
# ============================================================================

def run_setup_wizard() -> Optional[Dict]:
    """Run the first-time setup wizard. Returns config or None if cancelled."""
    log.info("🚀 Running first-time setup wizard...")
    
    # Welcome message
    show_alert(
        "🎫 Bem-vindo ao Jira Ticket Monitor!",
        "Vamos configurar o app em alguns passos rápidos.\\n\\n"
        "Você vai precisar:\\n"
        "• URL do seu Jira\\n"
        "• Seu email\\n"
        "• Um API Token",
        "info"
    )
    
    # Get Jira URL
    jira_url = show_input_dialog(
        "Passo 1/4 - URL do Jira",
        "Qual é a URL do seu Jira?",
        "https://empresa.atlassian.net/"
    )
    if not jira_url:
        return None
    
    # Get email
    email = show_input_dialog(
        "Passo 2/4 - Email",
        "Qual é o seu email do Jira?",
        ""
    )
    if not email:
        return None
    
    # Get API token
    api_token = show_input_dialog(
        "Passo 3/4 - API Token",
        "Cole seu API Token do Jira.\\n\\n"
        "Para gerar um token, acesse:\\n"
        "https://id.atlassian.com/manage/api-tokens",
        "",
        hidden=True
    )
    if not api_token:
        return None
    
    # Get project key
    project = show_input_dialog(
        "Passo 4/4 - Projeto",
        "Qual é a chave do projeto? (ex: IT, PROJ, HELP)",
        "IT"
    )
    if not project:
        return None
    
    # Ask about auto-start
    auto_start = show_yes_no_dialog(
        "Auto-Start",
        "Deseja que o monitor inicie automaticamente\\nquando você ligar o Mac?"
    )
    
    # Create config
    config = {
        "jira_url": jira_url.strip().rstrip('/') + '/',
        "username": email.strip(),
        "api_token": api_token.strip(),
        "project_key": project.strip().upper(),
        "refresh_interval": 60,
        "jql_query": f'project = {project.strip().upper()} AND assignee = currentUser() AND status IN ("Waiting for Support", "Waiting for Customer", "Open", "In Progress")'
    }
    
    # Save config
    save_config(config)
    
    # Setup auto-start if requested
    if auto_start:
        setup_autostart()
    
    show_alert(
        "✅ Configuração Concluída!",
        "O Jira Ticket Monitor está pronto!\\n\\n"
        "O ícone 🎫 aparecerá na sua menu bar.\\n\\n"
        "Clique nele para ver seus tickets.",
        "info"
    )
    
    return config


def load_config() -> Optional[Dict]:
    """Load configuration from file."""
    if not CONFIG_FILE.exists():
        return None
    
    try:
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except:
        return None


def save_config(config: Dict):
    """Save configuration to file."""
    APP_SUPPORT_DIR.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump(config, f, indent=2, ensure_ascii=False)
    log.info(f"💾 Config saved to {CONFIG_FILE}")


def setup_autostart():
    """Configure auto-start on login."""
    plist_path = Path.home() / "Library" / "LaunchAgents" / f"{BUNDLE_ID}.plist"
    plist_path.parent.mkdir(parents=True, exist_ok=True)
    
    # Get the app bundle path
    app_path = get_app_path()
    
    plist_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{BUNDLE_ID}</string>
    <key>ProgramArguments</key>
    <array>
        <string>/usr/bin/open</string>
        <string>-a</string>
        <string>{app_path}</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
</dict>
</plist>"""
    
    with open(plist_path, 'w') as f:
        f.write(plist_content)
    
    subprocess.run(["launchctl", "unload", str(plist_path)], capture_output=True)
    subprocess.run(["launchctl", "load", str(plist_path)], capture_output=True)
    log.info("🚀 Auto-start configured")


def remove_autostart():
    """Remove auto-start configuration."""
    plist_path = Path.home() / "Library" / "LaunchAgents" / f"{BUNDLE_ID}.plist"
    if plist_path.exists():
        subprocess.run(["launchctl", "unload", str(plist_path)], capture_output=True)
        plist_path.unlink()
        log.info("🛑 Auto-start removed")


def get_app_path() -> str:
    """Get the path to the app bundle."""
    # If running from .app bundle
    if '.app' in sys.executable:
        parts = sys.executable.split('.app')
        return parts[0] + '.app'
    
    # If running directly, return the script path
    return str(Path(__file__).parent / "Jira Ticket Monitor.app")


def is_autostart_enabled() -> bool:
    """Check if auto-start is enabled."""
    plist_path = Path.home() / "Library" / "LaunchAgents" / f"{BUNDLE_ID}.plist"
    return plist_path.exists()


# ============================================================================
# SLA STATUS
# ============================================================================

class SLAStatus:
    OK = "ok"
    WARNING = "warning"
    BREACHED = "breached"
    
    @staticmethod
    def get_icon(status: str) -> str:
        icons = {SLAStatus.OK: "🟢", SLAStatus.WARNING: "🟡", SLAStatus.BREACHED: "🔴"}
        return icons.get(status, "⚪")


def analyze_ticket_sla(ticket: Dict) -> Tuple[str, Optional[str], Optional[int]]:
    """
    Analyze SLA status for a ticket.
    
    IMPORTANT: Only considers ONGOING SLAs (not completed ones).
    If a ticket was responded (SLA completed), it shows as OK (green),
    even if the initial SLA was breached. This prevents visual pollution
    and allows focus on tickets that actually need attention.
    """
    fields = ticket.get('fields', {})
    worst_status = SLAStatus.OK
    worst_sla_name = None
    worst_remaining = None
    
    for field_name in SLA_FIELDS:
        sla_data = fields.get(field_name)
        if not sla_data or not isinstance(sla_data, dict):
            continue
        
        sla_name = sla_data.get('name', field_name)
        
        # Only check ONGOING cycles - these are the ones that need attention
        ongoing = sla_data.get('ongoingCycle')
        if ongoing:
            breached = ongoing.get('breached', False)
            remaining = ongoing.get('remainingTime', {}).get('millis')
            
            if breached:
                if worst_status != SLAStatus.BREACHED:
                    worst_status = SLAStatus.BREACHED
                    worst_sla_name = sla_name
                    worst_remaining = remaining
            elif remaining is not None and remaining < SLA_WARNING_THRESHOLD_MS:
                if worst_status == SLAStatus.OK:
                    worst_status = SLAStatus.WARNING
                    worst_sla_name = sla_name
                    worst_remaining = remaining
        
        # REMOVED: completedCycles check
        # Completed SLAs (already responded/resolved) should NOT affect status.
        # If the user already responded, the ticket should show as OK (green),
        # allowing focus on tickets that still need action.
    
    return worst_status, worst_sla_name, worst_remaining


def format_time_remaining(millis: Optional[int]) -> str:
    """Format milliseconds as human-readable time."""
    if millis is None:
        return ""
    prefix = "-" if millis < 0 else ""
    millis = abs(millis)
    hours = millis // (60 * 60 * 1000)
    minutes = (millis % (60 * 60 * 1000)) // (60 * 1000)
    return f"{prefix}{hours}h {minutes}m" if hours > 0 else f"{prefix}{minutes}m"


# ============================================================================
# JIRA MONITOR
# ============================================================================

class JiraMonitor:
    """Handles Jira API interactions."""

    def __init__(self, config: Dict):
        self.config = config
        self.jira_url = config['jira_url'].rstrip('/')
        self.auth = HTTPBasicAuth(config['username'], config['api_token'])
        self.headers = {"Accept": "application/json", "Content-Type": "application/json"}

    def fetch_tickets(self) -> List[Dict]:
        """Fetch tickets from Jira."""
        try:
            url = f"{self.jira_url}/rest/api/3/search/jql"
            fields = ["summary", "status", "priority", "updated", "issuetype"] + SLA_FIELDS
            params = {
                "jql": self.config['jql_query'],
                "fields": ",".join(fields),
                "maxResults": 50
            }
            
            response = requests.get(url, headers=self.headers, auth=self.auth, params=params, timeout=15)
            response.raise_for_status()
            return response.json().get('issues', [])
        except Exception as e:
            log.error(f"Error fetching tickets: {e}")
            return []

    def get_ticket_url(self, ticket_key: str) -> str:
        return f"{self.jira_url}/browse/{ticket_key}"

    def test_connection(self) -> Tuple[bool, str]:
        """Test the Jira connection."""
        try:
            url = f"{self.jira_url}/rest/api/3/myself"
            response = requests.get(url, headers=self.headers, auth=self.auth, timeout=10)
            if response.status_code == 200:
                data = response.json()
                return True, data.get('displayName', 'Connected')
            else:
                return False, f"HTTP {response.status_code}"
        except Exception as e:
            return False, str(e)


# ============================================================================
# MENU BAR APP
# ============================================================================

class JiraMenuBarApp(rumps.App):
    """Menu bar application."""

    def __init__(self, config: Dict):
        log.info("🎫 Starting Jira Ticket Monitor")
        
        self.config = config
        self.jira = JiraMonitor(config)
        self.tickets = []
        self.ticket_sla_status = {}
        self.last_update = None
        self.refresh_count = 0
        self._pending_tickets = None
        
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="JiraAPI")

        super().__init__(name=APP_NAME, title="🎫 --", quit_button=None)
        
        self._build_menu()
        self._schedule_fetch()

    def _get_overall_status(self) -> str:
        if not self.tickets:
            return SLAStatus.OK
        has_warning = False
        for ticket in self.tickets:
            status = self.ticket_sla_status.get(ticket['key'], (SLAStatus.OK,))[0]
            if status == SLAStatus.BREACHED:
                return SLAStatus.BREACHED
            if status == SLAStatus.WARNING:
                has_warning = True
        return SLAStatus.WARNING if has_warning else SLAStatus.OK

    def _get_title(self) -> str:
        count = len(self.tickets)
        if count == 0:
            return "🎫 ✅"
        status = self._get_overall_status()
        indicator = SLAStatus.get_icon(status)
        return f"🎫 {count} {indicator}" if count < 100 else f"🎫 99+ {indicator}"

    def _build_menu(self):
        """Build the menu."""
        self.menu.clear()
        
        # Header
        overall_status = self._get_overall_status()
        status_text = {
            SLAStatus.OK: "✅ Tudo OK",
            SLAStatus.WARNING: "⚠️ SLA próximo de vencer",
            SLAStatus.BREACHED: "🚨 SLA vencido!",
        }.get(overall_status, "📊 Jira Monitor")
        
        header = rumps.MenuItem(f"📊 {status_text}")
        header.set_callback(None)
        self.menu.add(header)
        self.menu.add(rumps.separator)

        # Refresh
        self.menu.add(rumps.MenuItem("🔄 Atualizar Agora", callback=self.manual_refresh))
        
        if self.last_update:
            time_item = rumps.MenuItem(f"⏱️ Atualizado: {self.last_update.strftime('%H:%M:%S')}")
            time_item.set_callback(None)
            self.menu.add(time_item)
        
        self.menu.add(rumps.separator)

        # Tickets
        if not self.tickets:
            no_tickets = rumps.MenuItem("✨ Nenhum ticket encontrado")
            no_tickets.set_callback(None)
            self.menu.add(no_tickets)
        else:
            # Count by status
            breached = sum(1 for t in self.tickets if self.ticket_sla_status.get(t['key'], (SLAStatus.OK,))[0] == SLAStatus.BREACHED)
            warning = sum(1 for t in self.tickets if self.ticket_sla_status.get(t['key'], (SLAStatus.OK,))[0] == SLAStatus.WARNING)
            ok = len(self.tickets) - breached - warning
            
            summary = rumps.MenuItem(f"🔴 {breached}  🟡 {warning}  🟢 {ok}")
            summary.set_callback(None)
            self.menu.add(summary)
            self.menu.add(rumps.separator)

            # Sort tickets by urgency
            def priority(t):
                s = self.ticket_sla_status.get(t['key'], (SLAStatus.OK,))[0]
                return 0 if s == SLAStatus.BREACHED else (1 if s == SLAStatus.WARNING else 2)
            
            for ticket in sorted(self.tickets, key=priority)[:15]:
                key = ticket['key']
                summary_text = ticket['fields']['summary'][:40]
                if len(ticket['fields']['summary']) > 40:
                    summary_text += "..."
                
                sla_status, _, remaining = self.ticket_sla_status.get(key, (SLAStatus.OK, None, None))
                icon = SLAStatus.get_icon(sla_status)
                time_str = f" ({format_time_remaining(remaining)})" if remaining and sla_status != SLAStatus.OK else ""
                
                item = rumps.MenuItem(f"{icon} {key}: {summary_text}{time_str}",
                                      callback=lambda _, t=ticket: self.open_ticket(t))
                self.menu.add(item)

        self.menu.add(rumps.separator)
        
        # Actions
        self.menu.add(rumps.MenuItem("🌐 Abrir Jira", callback=self.open_jira))
        self.menu.add(rumps.MenuItem("📋 Ver Logs", callback=self.open_logs))
        
        self.menu.add(rumps.separator)
        
        # Settings submenu
        settings_menu = rumps.MenuItem("⚙️ Configurações")
        settings_menu.add(rumps.MenuItem("Editar Email...", callback=self.edit_email))
        settings_menu.add(rumps.MenuItem("Editar API Token...", callback=self.edit_api_token))
        settings_menu.add(rumps.MenuItem("Editar URL do Jira...", callback=self.edit_jira_url))
        settings_menu.add(rumps.MenuItem("Editar JQL...", callback=self.edit_jql))
        settings_menu.add(rumps.separator)
        
        # Auto-start toggle
        autostart_text = "✓ Auto-start ativado" if is_autostart_enabled() else "Auto-start desativado"
        settings_menu.add(rumps.MenuItem(autostart_text, callback=self.toggle_autostart))
        
        settings_menu.add(rumps.separator)
        settings_menu.add(rumps.MenuItem("Testar Conexão", callback=self.test_connection))
        
        self.menu.add(settings_menu)
        
        self.menu.add(rumps.separator)
        self.menu.add(rumps.MenuItem("Sair", callback=self._quit_app))

    def _schedule_fetch(self):
        self.executor.submit(self._fetch_in_background)

    def _fetch_in_background(self):
        self.refresh_count += 1
        log.info(f"🔄 Refresh #{self.refresh_count}...")
        
        try:
            tickets = self.jira.fetch_tickets()
            sla_status = {}
            for ticket in tickets:
                status, sla_name, remaining = analyze_ticket_sla(ticket)
                sla_status[ticket['key']] = (status, sla_name, remaining)
            
            self._pending_tickets = tickets
            self._pending_sla_status = sla_status
            log.info(f"✅ Fetched {len(tickets)} tickets")
        except Exception as e:
            log.exception(f"Error: {e}")
            self._pending_tickets = []
            self._pending_sla_status = {}

    @rumps.timer(1)
    def _check_pending_update(self, _):
        if self._pending_tickets is not None:
            self.tickets = self._pending_tickets
            self.ticket_sla_status = getattr(self, '_pending_sla_status', {})
            self._pending_tickets = None
            self.last_update = datetime.now()
            self.title = self._get_title()
            self._build_menu()

    @rumps.timer(60)
    def _periodic_refresh(self, _):
        self._schedule_fetch()

    def manual_refresh(self, _):
        log.info("👆 Manual refresh")
        self._schedule_fetch()

    def open_ticket(self, ticket: Dict):
        webbrowser.open(self.jira.get_ticket_url(ticket['key']))

    def open_jira(self, _):
        webbrowser.open(f"{self.config['jira_url']}/jira/software/projects/{self.config.get('project_key', 'IT')}/boards")

    def open_logs(self, _):
        os.system(f'open "{LOG_FILE}"')

    def edit_email(self, _):
        new_value = show_input_dialog("Editar Email", "Seu email:", self.config.get('username', ''))
        if new_value:
            self.config['username'] = new_value
            save_config(self.config)
            self.jira = JiraMonitor(self.config)
            self._schedule_fetch()

    def edit_api_token(self, _):
        new_value = show_input_dialog("Editar API Token", "Novo API Token:", "", hidden=True)
        if new_value:
            self.config['api_token'] = new_value
            save_config(self.config)
            self.jira = JiraMonitor(self.config)
            self._schedule_fetch()

    def edit_jira_url(self, _):
        new_value = show_input_dialog("Editar URL do Jira", "URL do Jira:", self.config.get('jira_url', ''))
        if new_value:
            self.config['jira_url'] = new_value.strip().rstrip('/') + '/'
            save_config(self.config)
            self.jira = JiraMonitor(self.config)
            self._schedule_fetch()

    def edit_jql(self, _):
        new_value = show_input_dialog("Editar JQL", "Query JQL:", self.config.get('jql_query', ''))
        if new_value:
            self.config['jql_query'] = new_value
            save_config(self.config)
            self._schedule_fetch()

    def toggle_autostart(self, _):
        if is_autostart_enabled():
            remove_autostart()
            show_alert("Auto-Start", "Auto-start desativado.", "info")
        else:
            setup_autostart()
            show_alert("Auto-Start", "Auto-start ativado!\\nO app iniciará automaticamente no próximo login.", "info")
        self._build_menu()

    def test_connection(self, _):
        log.info("🔌 Testing connection...")
        success, message = self.jira.test_connection()
        if success:
            show_alert("✅ Conexão OK", f"Conectado como: {message}", "info")
        else:
            show_alert("❌ Erro de Conexão", f"Não foi possível conectar:\\n{message}", "error")

    def _quit_app(self, _):
        log.info("👋 Quitting")
        rumps.quit_application()


# ============================================================================
# MAIN
# ============================================================================

def main():
    log.info("=" * 50)
    log.info(f"🎫 {APP_NAME} v{APP_VERSION}")
    log.info("=" * 50)
    
    # Load or create config
    config = load_config()
    
    if not config:
        # First run - show setup wizard
        config = run_setup_wizard()
        if not config:
            log.info("Setup cancelled")
            sys.exit(0)
    
    # Start the app
    app = JiraMenuBarApp(config)
    app.run()


if __name__ == "__main__":
    main()
