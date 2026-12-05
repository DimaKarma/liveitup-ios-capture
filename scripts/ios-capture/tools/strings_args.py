"""Prints the flow strings of one language as `NAME=value` lines (ASCII only), one per line, for run-capture.sh to turn into -e arguments.

  strings_args.py <strings_dir> <lang>

The values are Java regexes; every non-ASCII character was already written as a \\uXXXX escape by gen_strings.py, so nothing here depends on
the console encoding. Refuses a value with a newline or a non-ASCII character (a broken generation), and an empty name list.
"""
import json
import re
import sys

NAME = re.compile(r"^S_[A-Z0-9_]+$")


def main(strings_dir, lang):
    data = json.load(open("%s/%s.json" % (strings_dir, lang), encoding="utf-8"))
    if len(data) < 40:
        sys.exit("strings/%s.json has only %d names" % (lang, len(data)))
    for name in sorted(data):
        value = data[name]
        if not NAME.match(name) or "\n" in value or not value.isascii() or not value:
            sys.exit("bad string entry %r" % name)
        sys.stdout.write("%s=%s\n" % (name, value))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
