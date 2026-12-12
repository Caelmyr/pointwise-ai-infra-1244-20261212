"""Run the archive directly with a standard Python interpreter."""
import argparse
import json
from pathlib import Path
import sys

from .console import dispatch, initialize, OPERATIONS
from .database import connect, DomainError
from .http_api import server
from .observatory import bench, demo, fuzz


def positive(limit):
    def parse(value):
        number = int(value)
        if not 1 <= number <= limit:
            raise argparse.ArgumentTypeError(f'choose a value from 1 to {limit}')
        return number
    return parse


def main(argv=None):
    parser = argparse.ArgumentParser(description='Correlator band archive and imaging handoff')
    parser.add_argument('--db', default=':memory:')
    commands = parser.add_subparsers(dest='operation', required=True)
    for operation in sorted(OPERATIONS):
        commands.add_parser(operation).add_argument('input', nargs='?', default='-',
                                                    help='a JSON file, or - for stdin')
    commands.add_parser('demo').add_argument('--late-flag', action='store_true')
    benchmark = commands.add_parser('bench')
    benchmark.add_argument('--size', type=positive(250000), default=1000)
    benchmark.add_argument('--rounds', type=positive(100), default=3)
    randomized = commands.add_parser('fuzz')
    randomized.add_argument('--seed', type=int, default=710)
    randomized.add_argument('--rounds', type=positive(10000), default=24)
    web = commands.add_parser('serve')
    web.add_argument('--host', default='127.0.0.1')
    web.add_argument('--port', type=positive(65535), default=24750)
    options = parser.parse_args(argv)
    try:
        if options.operation == 'serve':
            if options.db == ':memory:':
                parser.error('serve needs a persistent --db path')
            with server(options.db, options.host, options.port) as httpd:
                try:
                    httpd.serve_forever()
                except KeyboardInterrupt:
                    pass
            return 0
        if options.operation == 'demo':
            result = demo(options.db, include_flag=options.late_flag)
        elif options.operation == 'bench':
            result = bench(options.size, options.rounds)
        elif options.operation == 'fuzz':
            result = fuzz(options.seed, options.rounds)
        else:
            source = sys.stdin.read() if options.input == '-' else Path(options.input).read_text(encoding='utf-8')
            payload = json.loads(source)
            with connect(options.db) as connection:
                initialize(connection)
                result = dispatch(connection, options.operation, payload)
    except (DomainError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(json.dumps({'error': str(exc), 'status': getattr(exc, 'status', 400)}), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
