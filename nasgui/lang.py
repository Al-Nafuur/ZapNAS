"""Texts of the backend. The German text doubles as the key."""
LANGUAGES = ("de", "en")
current = "de"

EN = {
    # General, login
    "Nicht gefunden.": "Not found.",
    "Bitte anmelden.": "Please log in.",
    "Angemeldet.": "Logged in.",
    "Abgemeldet.": "Logged out.",
    "Anfrage abgelehnt.": "Request rejected.",
    "Ungültige Anfrage.": "Invalid request.",
    "Anfrage zu groß oder ohne Länge.": "Request too large or without a length.",
    "Interner Fehler: %s": "Internal error: %s",
    "Fehler bei %s: %r": "Error at %s: %r",
    "Zu viele Fehlversuche. Bitte eine Minute warten.": "Too many failed attempts. Please wait a minute.",
    "Das Passwort stimmt nicht.": "Wrong password.",
    "Das Passwort braucht mindestens 8 Zeichen.": "The password needs at least 8 characters.",
    "Das bisherige Passwort stimmt nicht.": "The current password is wrong.",
    "Passwort geändert. Bitte neu anmelden.": "Password changed. Please log in again.",
    "Programm nicht gefunden: %s": "Program not found: %s",
    "Zeitüberschreitung bei %s": "%s timed out",
    "keine Ausgabe": "no output",
    "Ungültiger Wert für %s.": "Invalid value for %s.",
    "Steuerzeichen und Backslashes sind nicht erlaubt.": "Control characters and backslashes are not allowed.",
    "Unbekannte Sprache.": "Unknown language.",
    "Die Sprache ist jetzt Deutsch.": "The language is now English.",
    # Disks
    "Unbekannte Platte.": "Unknown disk.",
    "Keine SMART-Daten: ": "No SMART data: ",
    "USB-Sticks lassen sich nicht in den Standby schicken.": "USB sticks cannot be put into standby.",
    "%s ist im Standby.": "%s is in standby.",
    "Bitte 5 bis 720 Minuten oder „nie“ wählen.": "Please choose 5 to 720 minutes or \"never\".",
    "Für diese Platte gibt es kein Spindown-Skript.": "There is no spindown script for this disk.",
    "Die Platte schläft nicht mehr automatisch ein.": "The disk no longer spins down automatically.",
    "Die Platte schläft jetzt nach %d Minuten ohne Zugriff ein.": "The disk now spins down after %d minutes without access.",
    "Sekunden bis Spindown (%s)": "seconds until spindown (%s)",
    "%d Minuten": "%d minutes",
    "nie": "never",
    # Shares
    "Bitte einen vollständigen Pfad ohne Prozentzeichen angeben.": "Please enter a full path without percent signs.",
    "Der Ordner muss unterhalb von %s liegen.": "The folder must be below %s.",
    "Unter %s ist an dieser Stelle kein Laufwerk eingehängt.": "No drive is mounted at this place below %s.",
    "Dieses Laufwerk enthält das System (/usr oder /var) und wird nicht freigegeben.":
        "This drive holds the system (/usr or /var) and will not be shared.",
    "Den Ordner %s gibt es nicht.": "The folder %s does not exist.",
    "Ordner nicht lesbar: %s": "Cannot read folder: %s",
    "Keine Änderung.": "Nothing changed.",
    "testparm lehnt die Änderung ab, alter Stand ist wiederhergestellt: ":
        "testparm rejected the change, the previous state has been restored: ",
    "Samba erkennt die Freigabe nicht, alter Stand ist wiederhergestellt.":
        "Samba does not recognize the share, the previous state has been restored.",
    "Gespeichert. Samba hat nicht sofort neu geladen, bitte den Dienst neu starten.":
        "Saved. Samba did not reload right away, please restart the service.",
    "Gespeichert und von Samba übernommen.": "Saved and applied by Samba.",
    " Die Dateien bleiben erhalten.": " The files are kept.",
    "Dieser Name ist für Samba reserviert.": "This name is reserved by Samba.",
    "Der Name darf nur Buchstaben, Ziffern, Leerzeichen, Punkt, Binde- und Unterstrich enthalten.":
        "The name may only contain letters, digits, spaces, dots, hyphens and underscores.",
    "Ungültiger Benutzername in der Liste.": "Invalid user name in the list.",
    "Den Systembenutzer %s gibt es nicht.": "The system user %s does not exist.",
    "Eine Freigabe mit diesem Namen gibt es schon.": "A share with this name already exists.",
    "Diese Freigabe gibt es nicht mehr.": "This share no longer exists.",
    "Die Freigabe ist mehrfach definiert. Bitte von Hand bereinigen.":
        "The share is defined more than once. Please clean this up by hand.",
    "Dieser Abschnitt wird nicht gelöscht.": "This section will not be deleted.",
    "Freigabe nicht gefunden oder mehrfach definiert.": "Share not found or defined more than once.",
    # Users
    "Samba-Benutzer nicht lesbar: ": "Cannot read Samba users: ",
    "Benutzername: Kleinbuchstaben, Ziffern, Binde- und Unterstrich, höchstens 31 Zeichen.":
        "User name: lowercase letters, digits, hyphens and underscores, 31 characters at most.",
    "Das Passwort braucht 4 bis 120 Zeichen.": "The password needs 4 to 120 characters.",
    "Diesen Samba-Benutzer gibt es schon.": "This Samba user already exists.",
    "Diesen Samba-Benutzer gibt es nicht.": "This Samba user does not exist.",
    "Systembenutzer nicht angelegt: ": "System user not created: ",
    "Benutzer %s ist gespeichert.": "User %s has been saved.",
    "Samba-Zugang von %s ist entfernt.": "Samba access for %s has been removed.",
    # Services, logs, system
    "Samba (Windows-Freigaben)": "Samba (Windows shares)",
    "MiniDLNA (Medienserver)": "MiniDLNA (media server)",
    "Avahi (.local-Namen)": "Avahi (.local names)",
    "WSDD (Windows-Netzwerkumgebung)": "WSDD (Windows network discovery)",
    "minisatip (SAT>IP-Server)": "minisatip (SAT>IP server)",
    "Unbekannter Dienst oder unbekannte Aktion.": "Unknown service or action.",
    "%s wurde %s.": "%s has been %s.",
    "%s lässt sich nicht beenden.": "%s cannot be stopped.",
    "%s läuft nach dem Start nicht. Vielleicht steht der Grund in den Protokollen.":
        "%s is not running after the start. The logs may tell why.",
    "gestartet": "started",
    "gestoppt": "stopped",
    "neu gestartet": "restarted",
    "Unbekanntes Protokoll.": "Unknown log.",
    "Unbekannte Aktion.": "Unknown action.",
    "Die Box startet neu.": "The box is restarting.",
    "Die Box fährt herunter.": "The box is shutting down.",
    # Display (12 characters per screen at most)
    "Frei: ": "Free: ",
    "HDD aktiv": "HDD active",
    "Kein Netz": "No network",
    "Bitte mindestens eine Angabe und gültige Werte wählen.": "Please choose at least one item and valid values.",
    "Die Display-Anzeige ist gespeichert.": "The display settings have been saved.",
    "Das Display bleibt jetzt leer.": "The display now stays blank.",
    # Update
    "Es läuft schon ein Update.": "An update is already running.",
    "Update nicht eingespielt: %s": "Update not installed: %s",
    "Update auf %s eingespielt, Neustart folgt": "Update to %s installed, restarting",
    "Version %s ist eingespielt, die Oberfläche startet neu.": "Version %s has been installed, the interface is restarting.",
    "Das ist kein ZapNAS-Update.": "This is not a ZapNAS update.",
    "Die Versionsnummer im Update fehlt oder ist ungültig.": "The version number in the update is missing or invalid.",
    "Das Update enthält keine lesbaren Dateien.": "The update contains no readable files.",
    "Unzulässiger Dateiname im Update: %s": "File name not allowed in the update: %s",
    "Im Update fehlt: %s": "Missing from the update: %s",
    "Die Prüfsumme stimmt nicht. Die Datei ist beschädigt.": "The checksum does not match. The file is damaged.",
    "%s läuft nicht mit dem Python dieser Box: %s": "%s does not run with the Python on this box: %s",
    "Der Probelauf der neuen Version ist gescheitert: ": "The trial run of the new version failed: ",
    # Console
    "Neues Passwort für die Web-GUI (mind. 8 Zeichen): ": "New password for the web interface (at least 8 characters): ",
    "Noch einmal: ": "Repeat: ",
    "Die Passwörter stimmen nicht überein.": "The passwords do not match.",
    "Passwort gespeichert.": "Password saved.",
    "Noch kein Passwort gesetzt. Bitte zuerst: nasgui.py --set-password": "No password set yet. Please run first: nasgui.py --set-password",
    "%s %s auf Port %s": "%s %s on port %s",
}


def use(code):
    global current
    current = code if code in LANGUAGES else "de"


def tr(text):
    # Names such as "NFS" are the same in both languages and are not listed
    return EN.get(text, text) if current == "en" else text
