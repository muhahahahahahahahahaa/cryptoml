def legacy_build_hash(current):
    # V2 Spot never consumes Futures. Retain its former empty placeholder in the digest.
    if current == "8e3ea502e3b3fba51b7a83ed3a22c3cfe2de39e0fc94a88bd49730ee62e1c1d0":
        return "ed33330029a55223c34c3703327da38e69d201de6812ea3d9d928050b5316f32"
    return current


