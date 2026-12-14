"""Checked assembly helpers for optional Keystone-backed target features."""
import struct
import re

TARGET_AUDIT = []


def decoded_target(raw, address):
    """Decode a direct branch or PC-relative literal transfer independently."""
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    from capstone.arm import ARM_OP_IMM, ARM_OP_REG, ARM_OP_MEM, ARM_REG_PC
    decoder = Cs(CS_ARCH_ARM, CS_MODE_THUMB); decoder.detail = True
    ins = next(decoder.disasm(raw, address, count=1), None)
    if ins is None:
        raise ValueError(f'Cannot decode transfer at {address:#x}')
    if ins.mnemonic.startswith('ldr') and ins.operands[0].type == ARM_OP_REG and ins.operands[0].reg == ARM_REG_PC:
        mem = ins.operands[1]
        if mem.type != ARM_OP_MEM or mem.mem.base != ARM_REG_PC:
            raise ValueError('Only PC-relative literal transfers can be checked')
        literal = ((address + 4) & ~3) + mem.mem.disp
        offset = literal - address
        if offset < 0 or offset + 4 > len(raw):
            raise ValueError(f'Missing transfer literal at {literal:#x}')
        return ins.mnemonic, struct.unpack_from('<I', raw, offset)[0] & ~1, ins.size, literal
    if ins.mnemonic.startswith(('b', 'cb')) and ins.operands[-1].type == ARM_OP_IMM:
        return ins.mnemonic, ins.operands[-1].imm & 0xffffffff, ins.size, None
    raise ValueError(f'Not a direct transfer at {address:#x}: {ins.mnemonic}')


def check_target(raw, address, intended):
    mnemonic, decoded, size, literal = decoded_target(raw, address)
    if decoded != (intended & ~1):
        raise ValueError(f'Branch target mismatch at {address:#x}: intended {intended & ~1:#x}, decoded {decoded:#x}')
    TARGET_AUDIT.append(dict(address=address, mnemonic=mnemonic, intended_target=intended & ~1,
                             decoded_target=decoded, instruction_hex=raw[:size].hex(), literal_address=literal))


def _validate_assembly(source, raw, address, assembler):
    # Add zero-size labels, then ask the assembler for their values in a suffix
    # table. The prefix must remain byte-identical. This maps source statements
    # and forward labels without guessing instruction lengths or decoding data.
    statements = [s.strip() for s in re.split(r'[;\n]', source) if s.strip()]
    labels = {}; instructions = []; annotated = []
    for index, statement in enumerate(statements):
        marker = f'__z7_audit_{index}'
        annotated.append(marker + ': ' + statement)
        while (match := re.match(r'^([A-Za-z_.$][\w.$]*):\s*', statement)):
            labels[match[1]] = index; statement = statement[match.end():]
        instructions.append(statement)
    suffix = '; .balign 4; ' + '; '.join(f'.word __z7_audit_{i}' for i in range(len(statements)))
    mapped = bytes(assembler.asm('; '.join(annotated) + suffix, addr=address, as_bytes=True)[0])
    if mapped[:len(raw)] != raw:
        raise ValueError('Audit labels changed assembled code')
    positions = struct.unpack_from('<' + 'I' * len(statements), mapped, len(mapped) - 4 * len(statements))
    def value(expression):
        expression = expression.strip().lstrip('#')
        if expression in labels:
            return positions[labels[expression]]
        return int(expression, 0)
    words = {positions[i]: value(s[6:]) for i, s in enumerate(instructions) if s.startswith('.word ')}
    for i, statement in enumerate(instructions):
        if not statement or statement.startswith('.'):
            continue
        mnemonic = statement.split()[0].lower()
        direct = re.fullmatch(r'b(?:l|lx|\.w|eq|ne|cs|hs|cc|lo|mi|pl|vs|vc|hi|ls|ge|lt|gt|le|al)?(?:\.w|\.n)?', mnemonic)
        compare = mnemonic in ('cbz', 'cbnz')
        literal = mnemonic in ('ldr', 'ldr.w') and re.match(r'ldr(?:\.w)?\s+pc\s*,', statement, re.I)
        if direct or compare:
            operand = statement.split(None, 1)[1].split(',')[-1].strip()
            if re.fullmatch(r'(?:r\d+|lr|ip|pc)', operand):
                continue  # Indirect register transfers have no assembled displacement.
            check_target(raw[positions[i]-address:], positions[i], value(operand))
        elif literal:
            _, _, _, location = decoded_target(raw[positions[i]-address:], positions[i])
            if location not in words:
                raise ValueError(f'PC transfer has no explicit source literal at {location:#x}')
            check_target(raw[positions[i]-address:], positions[i], words[location])


def constant(register, value):
    return f'movw {register}, #{value & 65535}; movt {register}, #{value >> 16};'


def invoke(address, thumb=True):
    return constant('r12', address | 1 if thumb else address & ~1) + ' blx r12;'


def jump(site, target, length=8):
    if site % 4 == 0:
        code = bytes.fromhex('dff800f0') + struct.pack('<I', target | 1)
    else:
        code = bytes.fromhex('dff804f0 00bf') + struct.pack('<I', target | 1)
    if length < len(code) or (length - len(code)) % 2:
        raise ValueError('Jump does not fit the displaced instruction window')
    code += bytes.fromhex('00bf') * ((length - len(code)) // 2)
    check_target(code, site, target)
    return code


def assemble(source, address, capacity):
    try:
        from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB, KS_MODE_V8
    except ImportError as error:
        raise ValueError('Sound feature requires keystone-engine; install the sound optional dependency') from error
    assembler = Ks(KS_ARCH_ARM, KS_MODE_THUMB | KS_MODE_V8)
    raw, _ = assembler.asm(source, addr=address, as_bytes=True)
    if raw is None or len(raw) > capacity:
        raise ValueError(f'Assembled function exceeds its {capacity}-byte slot')
    _validate_assembly(source, bytes(raw), address, assembler)
    return bytes(raw)
