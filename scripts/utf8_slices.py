#!/usr/bin/env python3
"""Compare every subrange of five short records with Python's strict UTF-8 decoder."""
import argparse
from dataclasses import dataclass
from pathlib import Path

from differential import check_generated


RECORDS = (
    "A\0\r\n水".encode(),
    "é🚀".encode(),
    b"12345678\xed\xa0\x80",          # surrogate after an ASCII block
    b"\xfe\x80\xc0\x80\xf4\x90\x80\x80",
    b"\xf4\x8f\xbf\xbf\xe0\xa0\x80",  # U+10FFFF and U+0800
)


@dataclass(frozen=True)
class Record:
    payload: bytes

    def source(self):
        # Poison both ends so decoding the backing array fails even for valid input.
        data = b"\xff" + self.payload + b"\xff"
        items = ", ".join(f"{byte}u8" for byte in data)
        return """import "std:string" as text;

fn scan(borrow data: [u8]) -> void {
    for (mut i: i64 = 0; i <= array_len(data); i = i + 1) {
        for (mut end: i64 = i; end <= array_len(data); end = end + 1) {
            print(text::validate_utf8_slice(borrow data[i .. end]));
            match text::try_from_utf8_slice(borrow data[i .. end]) {
                text::FromUtf8::Ok { text: value } => { print(value); },
                text::FromUtf8::Invalid { offset: at } => { print(at); },
            }
        }
    }
}
""" + f"record: [u8; {len(data)}] = [{items}];\nscan(borrow record[1 .. {len(data) - 1}]);\n"

    def oracle(self):
        lines = []
        for start in range(len(self.payload) + 1):
            for end in range(start, len(self.payload) + 1):
                try:
                    decoded = self.payload[start:end].decode("utf-8")
                except UnicodeDecodeError as error:
                    lines.extend([str(error.start)] * 2)
                else:
                    lines.extend(["-1", decoded])
        return {"kind": "success", "stdout": "\n".join(lines) + "\n"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--verify-images", action="store_true",
                        help="replay saved IR and VM images after removing the source")
    args = parser.parse_args()
    cases = [Record(payload) for payload in RECORDS]
    raise SystemExit(check_generated(args.binary.resolve(), cases, "utf8", verify_ssa=True,
                                     verify_images=args.verify_images))
