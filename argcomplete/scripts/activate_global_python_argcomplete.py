#!/usr/bin/env python3
# PYTHON_ARGCOMPLETE_OK

# Copyright 2012-2023, Andrey Kislyuk and argcomplete contributors.
# Licensed under the Apache License. See https://github.com/kislyuk/argcomplete for more info.

"""
Activate the generic bash-completion script or zsh completion autoload function for the argcomplete module.
"""

from __future__ import annotations

import argparse
import os
import shutil
import site
import subprocess
import sys

import argcomplete

# PEP 366
__package__ = "argcomplete.scripts"

zsh_shellcode = """
# Begin added by argcomplete
fpath=( {zsh_fpath} "${{fpath[@]}}" )
# End added by argcomplete
"""

bash_shellcode = """
# Begin added by argcomplete
source "{activator}"
# End added by argcomplete
"""

bash_register_command = "complete -o default -o bashdefault -D -F _python_argcomplete_global\n"
bash_no_defaults = "__python_argcomplete_no_defaults=1\n"

parser: argparse.ArgumentParser = argparse.ArgumentParser(
    description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
)
parser.add_argument("-y", "--yes", help="automatically answer yes for all questions", action="store_true")
parser.add_argument(
    "--dest",
    type=os.path.expanduser,
    help='Specify the shell completion modules directory to install into, or "-" for stdout',
)
parser.add_argument("--user", help="Install into user directory", action="store_true")
parser.add_argument(
    "--no-defaults",
    dest="use_defaults",
    action="store_false",
    help="when argcomplete generates no matches for a command, do not fallback to readline's default completion "
    "(affects bash only)",
)
argcomplete.autocomplete(parser)
args = None


def get_local_dir() -> str:
    try:
        return subprocess.check_output(["brew", "--prefix"]).decode().strip()
    except (FileNotFoundError, subprocess.CalledProcessError):
        return "/usr/local"


def get_zsh_system_dir() -> str:
    return f"{get_local_dir()}/share/zsh/site-functions"


def get_bash_system_dir() -> str:
    if "BASH_COMPLETION_COMPAT_DIR" in os.environ:
        return os.environ["BASH_COMPLETION_COMPAT_DIR"]
    elif sys.platform == "darwin":
        return f"{get_local_dir()}/etc/bash_completion.d"  # created by homebrew
    else:
        return "/etc/bash_completion.d"  # created by bash-completion


def get_activator_dir() -> str:
    return os.path.join(os.path.abspath(os.path.dirname(argcomplete.__file__)), "bash_completion.d")


def get_activator_path() -> str:
    return os.path.join(get_activator_dir(), "_python-argcomplete")


def get_activator_code(use_defaults: bool) -> str:
    with open(get_activator_path()) as fh:
        code = fh.read()
    if use_defaults:
        return code
    return code.replace(bash_register_command, bash_register_command + "    " + bash_no_defaults)


def install_to_destination(dest: str) -> None:
    assert args is not None
    activator = get_activator_path()
    if dest == "-":
        sys.stdout.write(get_activator_code(args.use_defaults))
        return
    destdir = os.path.dirname(dest)
    if destdir and not os.path.exists(destdir):
        try:
            os.makedirs(destdir, exist_ok=True)
        except Exception as e:
            parser.error(
                f"path {destdir} does not exist and could not be created: {e}. Please run this command using sudo, or see --help for more options."
            )
    try:
        print(f"Installing {activator} to {dest}...", file=sys.stderr)
        dest_file = shutil.copy(activator, dest)
        if not args.use_defaults:
            with open(dest_file, "w") as fh:
                fh.write(get_activator_code(use_defaults=False))
        print("Installed.", file=sys.stderr)
    except Exception as e:
        parser.error(
            f"while installing to {dest}: {e}. Please run this command using sudo, or see --help for more options."
        )


def get_consent() -> bool:
    assert args is not None
    if args.yes is True:
        return True
    while True:
        res = input("OK to proceed? [y/n] ")
        if res.lower() not in {"y", "n", "yes", "no"}:
            print('Please answer "yes" or "no".', file=sys.stderr)
            continue
        return res.lower() in {"y", "yes"}


def append_to_config_file(path: str | os.PathLike[str], shellcode: str) -> None:
    if os.path.exists(path):
        with open(path, 'r') as fh:
            if shellcode in fh.read():
                print(f"The code already exists in the file {path}.", file=sys.stderr)
                return
        print(f"argcomplete needs to append to the file {path}. The following code will be appended:", file=sys.stderr)
        for line in shellcode.splitlines():
            print(">", line, file=sys.stderr)
        if not get_consent():
            print("Not added.", file=sys.stderr)
            return
    print(f"Adding shellcode to {path}...", file=sys.stderr)
    with open(path, "a") as fh:
        fh.write(shellcode)
    print("Added.", file=sys.stderr)


def link_zsh_user_rcfile(zsh_fpath: str | None = None) -> None:
    zsh_rcfile = os.path.join(os.path.expanduser(os.environ.get("ZDOTDIR", "~")), ".zshenv")
    append_to_config_file(zsh_rcfile, zsh_shellcode.format(zsh_fpath=zsh_fpath or get_activator_dir()))


def link_bash_user_rcfile() -> None:
    bash_completion_user_file = os.path.expanduser("~/.bash_completion")
    source_command = f'source "{get_activator_path()}"\n'
    shellcode = bash_shellcode.format(activator=get_activator_path())
    assert args is not None
    if not args.use_defaults:
        shellcode = shellcode.replace(source_command, source_command + bash_no_defaults)
    append_to_config_file(bash_completion_user_file, shellcode)


def link_user_rcfiles() -> None:
    # TODO: warn if running as superuser
    link_zsh_user_rcfile()
    link_bash_user_rcfile()


def add_zsh_system_dir_to_fpath_for_user() -> None:
    if "zsh" not in os.environ.get("SHELL", ""):
        return
    try:
        zsh_system_dir = get_zsh_system_dir()
        fpath_output = subprocess.check_output([os.environ["SHELL"], "-c", 'printf "%s\n" "${fpath[@]}"'])
        for fpath in fpath_output.decode().splitlines():
            if fpath == zsh_system_dir:
                return
        link_zsh_user_rcfile(zsh_fpath=zsh_system_dir)
    except (FileNotFoundError, subprocess.CalledProcessError):
        pass


def main() -> None:
    global args
    args = parser.parse_args()

    destinations = []

    if args.dest:
        if args.dest != "-" and not os.path.exists(args.dest):
            parser.error(f"directory {args.dest} was specified via --dest, but it does not exist")
        destinations.append(args.dest)
    elif site.ENABLE_USER_SITE and site.USER_SITE and site.USER_SITE in argcomplete.__file__:
        print(
            "Argcomplete was installed in the user site local directory. Defaulting to user installation.",
            file=sys.stderr,
        )
        link_user_rcfiles()
    elif sys.prefix != sys.base_prefix:
        print("Argcomplete was installed in a virtual environment. Defaulting to user installation.", file=sys.stderr)
        link_user_rcfiles()
    elif args.user:
        link_user_rcfiles()
    else:
        print("Defaulting to system-wide installation.", file=sys.stderr)
        destinations.append(f"{get_zsh_system_dir()}/_python-argcomplete")
        destinations.append(f"{get_bash_system_dir()}/python-argcomplete")

    for destination in destinations:
        install_to_destination(destination)

    add_zsh_system_dir_to_fpath_for_user()

    if args.dest is None:
        print("Please restart your shell or source the installed file to activate it.", file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())  # type: ignore[func-returns-value]
