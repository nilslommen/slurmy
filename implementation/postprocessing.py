"""Parse a postprocessor's SZS data protocol without inspecting solver output.

``python3 postprocessing.py LOG`` prints exactly five lines: ASCII JSON data,
known canonical status, known canonical output form, execution classification,
and raw status. Missing or unknown canonical fields are empty lines. The raw
status and JSON preserve custom values; no value is interpreted as a command.

With ``--certifier RESULT``, the verdict of the solver's certifier is added to the
data (see apply_certifier).
"""
from __future__ import annotations

import argparse
import json
import re
from collections.abc import Iterable

import szs

_DATA = re.compile(r'^\s*%?\s*SZS\s+data\s+([A-Za-z_][A-Za-z0-9_.-]{0,127})\s*=\s*(.*?)\s*$')
# The regular SZS lines (https://szs.tptp.org/) are accepted too:
# "SZS status VALUE ..." sets status, if VALUE is an SZS status; "SZS output start VALUE ..." sets output_start and
# "SZS output end VALUE ..." sets output_end.
_STATUS = re.compile(r'^\s*%?\s*SZS\s+status\s+([A-Za-z][A-Za-z0-9_(),]*)(?:\s.*)?$')
_OUTPUT = re.compile(r'^\s*%?\s*SZS\s+output\s+(start|end)\s+([A-Za-z][A-Za-z0-9_-]*)(?:\s.*)?$')


def parse_data(text: str | Iterable[str]) -> dict[str, str]:
    """Return literal, case-sensitive assignments; the first assignment of a name wins.

    Lines are "SZS data NAME=VALUE", or the regular "SZS status VALUE" (NAME status),
    "SZS output start VALUE" (NAME output_start) and "SZS output end VALUE" (NAME
    output_end). Later lines for a name already seen are ignored, and so
    are "SZS status" lines whose VALUE is not an SZS status. Without an
    explicit output, the output form is taken from output_end only: an output is
    complete only when its end line was produced (a solver stopped by a resource
    limit while printing it has a start line but no end line). Surrounding value whitespace is removed. Quotes, commas and
    equals signs are ordinary value characters, with no shell or JSON interpretation.
    """
    result = {}
    for line in text.splitlines() if isinstance(text, str) else text:
        line = line.rstrip('\r\n')
        match = _DATA.fullmatch(line)
        if match:
            name, value = match[1], match[2]
        elif match := _STATUS.fullmatch(line):
            if not szs.valid_status(match[1]):
                continue
            name, value = 'status', match[1]
        elif match := _OUTPUT.fullmatch(line):
            name, value = 'output_' + match[1], match[2]
        else:
            continue
        result.setdefault(name, value)
    if 'output' not in result and 'output_end' in result:
        result['output'] = result['output_end']
    return result


# What the certifier found: the value of "certified" and the text added to the display.
CERTIFIER_RESULTS = {'certified': ('yes', 'certified'), 'rejected': ('no', 'non-certified'),
                     'no-certificate': ('no', 'no certificate'), 'timeout': ('unchecked', 'certifier timeout'),
                     'memory-out': ('unchecked', 'certifier memory out'), 'error': ('unchecked', 'certifier error'),
                     'interrupted': ('unchecked', 'unchecked')}


def apply_certifier(data: dict[str, str], result: str, required: bool = False, **measurements) -> dict[str, str]:
    """Add the certifier's verdict to postprocessing DATA (changed in place and returned).

    The result is kept as certifier=RESULT with the certifier's measurements
    (certifier_cpu, certifier_wall, certifier_memory_kib, certifier_return_code). Only
    for a Success, the status the solver claims and the certificate is about, is it
    also kept as certified=yes, no or unchecked, as TermComp.py reports it, and added
    to the display text. If a certificate is required, a Success whose certificate was
    rejected or missing becomes an Error, and one whose certificate could not be
    checked Unknown; the solver's status is kept as claimed_status.
    """
    data['certifier'] = result
    for name, value in measurements.items():
        if value not in (None, ''):
            data['certifier_' + name] = str(value)
    if szs.ontology(szs.canonical(data.get('status', ''))) != 'Success':
        return data
    certified, text = CERTIFIER_RESULTS[result]
    data['certified'] = certified
    data['display'] = f"{data['display']}, {text}" if data.get('display') else text
    if required and certified != 'yes':
        data['claimed_status'] = data['status']
        data['status'] = 'Error' if certified == 'no' else 'Unknown'
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log', help='postprocessor stdout log')
    parser.add_argument('--certifier', choices=sorted(CERTIFIER_RESULTS), help="the certifier's result")
    parser.add_argument('--certificate-required', action='store_true')
    for name in ('return-code', 'cpu', 'wall', 'memory-kib'):
        parser.add_argument('--certifier-' + name, default='')
    args = parser.parse_args(argv)
    try:
        with open(args.log, encoding='utf-8', errors='replace') as stream:
            data = parse_data(stream)
    except OSError as exc:
        parser.exit(1, f'{parser.prog}: {exc}\n')
    if args.certifier:
        apply_certifier(data, args.certifier, args.certificate_required, return_code=args.certifier_return_code,
                        cpu=args.certifier_cpu, wall=args.certifier_wall, memory_kib=args.certifier_memory_kib)
    status = szs.canonical(data.get('status', ''))
    if not szs.mnemonic(status):
        status = ''
    output = szs.data_form(data.get('output', ''))
    if not szs.data_mnemonic(output):
        output = ''
    print(json.dumps(data, ensure_ascii=True))
    print(status)
    print(output)
    print(szs.execution_status(status) if status else '')
    print(data.get('status', ''))


if __name__ == '__main__':
    main()
