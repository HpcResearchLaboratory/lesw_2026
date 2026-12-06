#!/usr/bin/env python3
"""Per-tensor-role composition of GGUF models: python3 bench/gguf_composition.py model.gguf... > results/models.csv"""

import re
import struct
import sys

BLOCK = {0: ('F32', 1, 4), 1: ('F16', 1, 2), 8: ('Q8_0', 32, 34), 10: ('Q2_K', 256, 84),
         11: ('Q3_K', 256, 110), 12: ('Q4_K', 256, 144), 13: ('Q5_K', 256, 176),
         14: ('Q6_K', 256, 210), 30: ('BF16', 1, 2)}
SCALAR = {0: 'B', 1: 'b', 2: 'H', 3: 'h', 4: 'I', 5: 'i', 6: 'f', 7: '?', 10: 'Q', 11: 'q', 12: 'd'}


class Reader:
    def __init__(self, f):
        self.f = f

    def get(self, fmt):
        fmt = '<' + fmt
        return struct.unpack(fmt, self.f.read(struct.calcsize(fmt)))

    def string(self):
        (n,) = self.get('Q')
        return self.f.read(n).decode()

    def value(self, t):
        if t == 8:
            return self.string()
        if t == 9:
            et, n = self.get('IQ')
            return [self.value(et) for _ in range(n)]
        return self.get(SCALAR[t])[0]


def tensors(path):
    with open(path, 'rb') as f:
        r = Reader(f)
        magic, _, n_tensors, n_kv = r.get('4sIQQ')
        assert magic == b'GGUF', path
        for _ in range(n_kv):
            r.string()
            r.value(r.get('I')[0])
        for _ in range(n_tensors):
            name = r.string()
            (n_dims,) = r.get('I')
            dims = r.get('Q' * n_dims)
            ggml_type, _ = r.get('IQ')
            yield name, dims, ggml_type


def main():
    print('model,role,type,tensors,params,bytes')
    for path in sys.argv[1:]:
        model = re.search(r'(q\d_k_[a-z]|q\d_k|q8_0)', path.lower()).group(1)
        rows = {}
        for name, dims, ggml_type in tensors(path):
            kind, block, size = BLOCK[ggml_type]
            params = 1
            for d in dims:
                params *= d
            role = re.sub(r'^blk\.\d+\.', '', name).removesuffix('.weight')
            key = (role, kind)
            n, p, b = rows.get(key, (0, 0, 0))
            rows[key] = (n + 1, p + params, b + params // block * size)
        for (role, kind), (n, p, b) in sorted(rows.items()):
            print(f'{model},{role},{kind},{n},{p},{b}')


if __name__ == '__main__':
    main()
