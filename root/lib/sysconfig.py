"""Where Python is. Nothing can be compiled for Plan Π from inside."""
_PATHS = {"stdlib": "/lib", "platstdlib": "/lib", "purelib": "/home/python", "platlib": "/home/python", "include": "/lib", "scripts": "/bin", "data": "/home/python"}


def get_paths(scheme="planpi", vars=None, expand=True):
    return dict(_PATHS)


def get_path(name, scheme="planpi", vars=None, expand=True):
    return _PATHS[name]


def get_config_vars(*names):
    return [None] * len(names) if names else {}


def get_config_var(name):
    return None


def get_platform():
    return "planpi-i686"


def get_python_version():
    return "3.10"
