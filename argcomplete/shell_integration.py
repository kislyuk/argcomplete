# Copyright 2012-2023, Andrey Kislyuk and argcomplete contributors. Licensed under the terms of the
# `Apache License, Version 2.0 <http://www.apache.org/licenses/LICENSE-2.0>`_. Distribution of the LICENSE and NOTICE
# files with source copies of this package and derivative works is **REQUIRED** as specified by the Apache License.
# See https://github.com/kislyuk/argcomplete for more info.

from __future__ import annotations

from collections.abc import Iterable
from shlex import quote

# These helpers are also embedded in the standalone global completion script.
bash_helpers = r"""# Run something, muting output or redirecting it to the debug stream
# depending on the value of _ARC_DEBUG.
# If ARGCOMPLETE_USE_TEMPFILES is set, use tempfiles for IPC.
__python_argcomplete_run() {
    if [[ -z "${ARGCOMPLETE_USE_TEMPFILES-}" ]]; then
        __python_argcomplete_run_inner "$@"
        return
    fi
    local tmpfile="$(mktemp)"
    _ARGCOMPLETE_STDOUT_FILENAME="$tmpfile" __python_argcomplete_run_inner "$@"
    local code=$?
    cat "$tmpfile"
    rm "$tmpfile"
    return $code
}

__python_argcomplete_run_inner() {
    local -x PYTHONSAFEPATH=1
    if [[ -z "${_ARC_DEBUG-}" ]]; then
        "$@" 8>&1 9>&2 1>/dev/null 2>&1 </dev/null
    else
        "$@" 8>&1 9>&2 1>&9 2>&1 </dev/null
    fi
}

__python_argcomplete_zsh_register() {
    local handler="$1"
    shift
    # During completion, compinit has already registered this file via #compdef.
    if (( $+compstate )); then
        "$handler"
    else
        compdef "$handler" "$@"
    fi
}

# Set the caller's completion_line and completion_point.
__python_argcomplete_zsh_context() {
    # Use only the current command up to the cursor. Zsh strips enclosing
    # quotes from PREFIX, so keep any quoted spaces in the same word.
    local completion_prefix="$IPREFIX$PREFIX"
    [[ -n ${compstate[quote]} ]] && completion_prefix="${(q)completion_prefix}"
    completion_line="${(j: :)words[1,CURRENT-1]} $completion_prefix"
    completion_point="${#completion_line}"
}

# The caller supplies executable, completion_line and completion_point.
# The command length ($#) includes any interpreter arguments, so it also
# tells argcomplete where the user arguments begin.
__python_argcomplete_zsh() {
    setopt local_options NO_BASH_REMATCH
    local IFS=$'\013'
    local completions
    completions=($(IFS="$IFS" \
        COMP_LINE="$completion_line" \
        COMP_POINT="$completion_point" \
        _ARGCOMPLETE=$# \
        _ARGCOMPLETE_SHELL="zsh" \
        _ARGCOMPLETE_SUPPRESS_SPACE=1 \
        __python_argcomplete_run "$@"))
    # Keep the typed tilde in the word and let _describe quote the rest.
    local tilde_prefix='~'
    [[ $PREFIX != '~'* && $PREFIX == *'=~'* ]] && tilde_prefix="${PREFIX%%=*}=~"
    if [[ -z ${compstate[quote]} && $PREFIX == "$tilde_prefix"* && ${words[CURRENT]} == "$tilde_prefix"* &&
          -z "${completions[@]:#"$tilde_prefix"*}" ]]; then
        compset -p "${#tilde_prefix}"
        completions=("${completions[@]#"$tilde_prefix"}")
    fi
    local nospace=()
    if [[ "${completions-}" =~ ([^\\\\]): && "${match[1]}" =~ [=/:] ]]; then
        nospace=(-S '')
    fi
    _describe -V "$executable" completions "${nospace[@]}"
}

__python_argcomplete_bash() {
    local IFS=$'\013'
    local suppress_space="$1"
    shift
    # Completions inside quotes are not escaped, so keep the shell from globbing them.
    local glob_was_disabled=0
    [[ $- == *f* ]] && glob_was_disabled=1
    set -f
    COMPREPLY=($(IFS="$IFS" \
        COMP_LINE="$COMP_LINE" \
        COMP_POINT="$COMP_POINT" \
        COMP_TYPE="$COMP_TYPE" \
        _ARGCOMPLETE_COMP_WORDBREAKS="$COMP_WORDBREAKS" \
        _ARGCOMPLETE=$# \
        _ARGCOMPLETE_SHELL="bash" \
        _ARGCOMPLETE_SUPPRESS_SPACE=$suppress_space \
        __python_argcomplete_run "$@"))
    local argcomplete_status=$?
    [[ $glob_was_disabled == 1 ]] || set +f
    if [[ $argcomplete_status != 0 ]]; then
        unset COMPREPLY
    elif [[ $suppress_space == 1 ]] && [[ "${COMPREPLY-}" =~ [=/:]$ ]]; then
        compopt -o nospace
    fi
}
"""

bashcode = r"""#compdef %(executables)s
%(helpers)s
_python_argcomplete%(function_suffix)s() {
    local script="%(argcomplete_script)s"
    if [[ -n "${ZSH_VERSION-}" ]]; then
        local executable="${words[1]}" completion_line completion_point
        __python_argcomplete_zsh_context
        __python_argcomplete_zsh "${script:-$executable}"
    else
        local suppress_space=0
        if compopt +o nospace 2> /dev/null; then
            suppress_space=1
        fi
        __python_argcomplete_bash "$suppress_space" "${script:-$1}"
    fi
}
if [[ -z "${ZSH_VERSION-}" ]]; then
    complete %(complete_opts)s -F _python_argcomplete%(function_suffix)s %(executables)s
else
    __python_argcomplete_zsh_register _python_argcomplete%(function_suffix)s %(executables)s
fi
"""

tcshcode = """\
complete "%(executable)s" 'p@*@`env PYTHONSAFEPATH=1 python-argcomplete-tcsh "%(argcomplete_script)s"`@' ;
"""

fishcode = r"""
function __fish_%(function_name)s_complete
    set -lx PYTHONSAFEPATH 1
    set -lx _ARGCOMPLETE 1
    set -lx _ARGCOMPLETE_DFS \t
    set -lx _ARGCOMPLETE_IFS \n
    set -lx _ARGCOMPLETE_SUPPRESS_SPACE 1
    set -lx _ARGCOMPLETE_SHELL fish
    set -lx COMP_LINE (commandline -p)
    set -lx COMP_POINT (string length (commandline -cp))
    set -lx COMP_TYPE
    if set -q _ARC_DEBUG
        %(argcomplete_script)s 8>&1 9>&2 1>&9 2>&1
    else
        %(argcomplete_script)s 8>&1 9>&2 1>/dev/null 2>&1
    end
end
complete %(completion_arg)s %(executable)s -f -a '(__fish_%(function_name)s_complete)'
"""

powershell_code = r"""
Register-ArgumentCompleter -Native -CommandName %(executable)s -ScriptBlock {
    param($commandName, $wordToComplete, $cursorPosition)
    $completion_file = New-TemporaryFile
    $env:ARGCOMPLETE_USE_TEMPFILES = 1
    $env:_ARGCOMPLETE_STDOUT_FILENAME = $completion_file
    $env:COMP_LINE = $wordToComplete
    $env:COMP_POINT = $cursorPosition
    $env:_ARGCOMPLETE = 1
    $env:_ARGCOMPLETE_SUPPRESS_SPACE = 1
    $env:_ARGCOMPLETE_IFS = "`n"
    $env:_ARGCOMPLETE_SHELL = "powershell"
    $previousPythonSafePath = $env:PYTHONSAFEPATH
    try {
        $env:PYTHONSAFEPATH = '1'
        %(argcomplete_script)s 2>&1 | Out-Null
    } finally {
        $env:PYTHONSAFEPATH = $previousPythonSafePath
    }

    Get-Content -Encoding UTF8 $completion_file | ForEach-Object {
        $escaped = [System.Management.Automation.Language.CodeGeneration]::EscapeSingleQuotedStringContent($_)
        $quoted = "'" + $escaped + "'"
        [System.Management.Automation.CompletionResult]::new($quoted, $_, "ParameterValue", $_)
    }
    Remove-Item $completion_file, Env:\_ARGCOMPLETE_STDOUT_FILENAME, Env:\ARGCOMPLETE_USE_TEMPFILES, Env:\COMP_LINE, Env:\COMP_POINT, Env:\_ARGCOMPLETE, Env:\_ARGCOMPLETE_SUPPRESS_SPACE, Env:\_ARGCOMPLETE_IFS, Env:\_ARGCOMPLETE_SHELL
}
"""

shell_codes = {"bash": bashcode, "tcsh": tcshcode, "fish": fishcode, "powershell": powershell_code}


def shellcode(
    executables: Iterable[str],
    use_defaults: bool = True,
    shell: str = "bash",
    complete_arguments: Iterable[str] | None = None,
    argcomplete_script: str | None = None,
) -> str:
    """
    Provide the shell code required to register a python executable for use with the argcomplete module.

    :param list(str) executables: Executables to be completed (when invoked exactly with this name)
    :param bool use_defaults: Whether to fallback to readline's default completion when no matches are generated
        (affects bash only)
    :param str shell: Name of the shell to output code for
    :param complete_arguments: Arguments to call complete with (affects bash only)
    :type complete_arguments: list(str) or None
    :param argcomplete_script: Script to call complete with, if not the executable to complete.
        If supplied, will be used to complete *all* passed executables.
    :type argcomplete_script: str or None
    """

    if complete_arguments is None:
        complete_options = "-o nospace -o default -o bashdefault" if use_defaults else "-o nospace -o bashdefault"
    else:
        complete_options = " ".join(complete_arguments)

    if shell == "bash" or shell == "zsh":
        quoted_executables = [quote(i) for i in executables]
        executables_list = " ".join(quoted_executables)
        script = argcomplete_script
        if script:
            # If the script path contain a space, this would generate an invalid function name.
            function_suffix = "_" + script.replace(" ", "_SPACE_")
        else:
            script = ""
            function_suffix = ""
        code = bashcode % {
            "helpers": bash_helpers,
            "complete_opts": complete_options,
            "executables": executables_list,
            "argcomplete_script": script,
            "function_suffix": function_suffix,
        }
    elif shell == "fish":
        code = ""
        for executable in executables:
            script = argcomplete_script or executable
            completion_arg = "--path" if "/" in executable else "--command"  # use path for absolute paths
            function_name = executable.replace("/", "_")  # / not allowed in function name

            code += fishcode % {
                "executable": executable,
                "argcomplete_script": script,
                "completion_arg": completion_arg,
                "function_name": function_name,
            }
    elif shell == "powershell":
        code = ""
        for executable in executables:
            script = argcomplete_script or executable
            code += powershell_code % {"executable": executable, "argcomplete_script": script}

    else:
        code = ""
        for executable in executables:
            script = argcomplete_script
            # If no script was specified, default to the executable being completed.
            if not script:
                script = executable
            code += shell_codes.get(shell, "") % {"executable": executable, "argcomplete_script": script}

    return code
