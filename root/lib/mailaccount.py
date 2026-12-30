"""Mail accounts: which servers an address most likely has, and what their owners want. For /apps/mail.py and /apps/faces.py."""
SERVERS = {"gmail.com": "imap.gmail.com", "googlemail.com": "imap.gmail.com", "icloud.com": "imap.mail.me.com", "me.com": "imap.mail.me.com",
           "mac.com": "imap.mail.me.com", "ymail.com": "imap.mail.yahoo.com", "aol.com": "imap.aol.com", "fastmail.com": "imap.fastmail.com",
           "gmx.de": "imap.gmx.net", "gmx.net": "imap.gmx.net", "gmx.com": "imap.gmx.com"}
OWN_PASSWORD = {"gmail.com": "Google", "googlemail.com": "Google", "icloud.com": "Apple", "me.com": "Apple", "mac.com": "Apple", "ymail.com": "Yahoo", "aol.com": "AOL"}
CLOSED = "outlook", "hotmail", "live", "msn"

SENDERS = {"imap.gmail.com": "smtp.gmail.com", "imap.mail.me.com": "smtp.mail.me.com", "imap.mail.yahoo.com": "smtp.mail.yahoo.com", "imap.aol.com": "smtp.aol.com",
           "imap.fastmail.com": "smtp.fastmail.com", "imap.gmx.net": "mail.gmx.net", "imap.gmx.com": "mail.gmx.com"}


def load(path):
    out = {}
    try:
        with open(path) as f:
            for line in f.read(65536).split("\n"):
                name, colon, value = line.partition(": ")
                if colon and name not in out:
                    out[name] = value
    except (OSError, UnicodeError):
        pass
    return out


def servers(address):
    """Where the mail of an address is most likely."""
    domain = address.rpartition("@")[2].lower().strip()
    if domain.startswith("yahoo."):
        return "imap.mail.yahoo.com"
    return SERVERS.get(domain) or f"imap.{domain} mail.{domain}"


def advice(address):
    domain = address.rpartition("@")[2].lower().strip()
    if domain.split(".")[0] in CLOSED:
        return "Microsoft lets no program in with a password any more: this address won't work here."
    who = "Yahoo" if domain.startswith("yahoo.") else OWN_PASSWORD.get(domain)
    if who:
        return f"{who} wants an \"app password\" here, not your usual one. You can make it in your account there, under Security."
    return "The server is found from the address. Fill it in only if that fails."


def senders(address, imap=""):
    """Where to send it with; imap: the server that has the mail, if that is known."""
    first = (imap or servers(address)).split()[0].partition(":")[0]
    if first in SENDERS:
        return SENDERS[first]
    domain = address.rpartition("@")[2].lower().strip()
    return " ".join(dict.fromkeys(([imap.split()[0].partition(":")[0]] if imap else []) + [f"smtp.{domain}", f"mail.{domain}"]))
