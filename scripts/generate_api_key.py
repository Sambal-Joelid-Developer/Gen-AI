#!/usr/bin/env python3
"""Generator API key yang aman untuk Sambal Joelid AI Service.

Usage:
    python scripts/generate_api_key.py                    # Generate 1 key development
    python scripts/generate_api_key.py --env live         # Generate 1 key production
    python scripts/generate_api_key.py --count 3          # Generate 3 keys development
    python scripts/generate_api_key.py --env live -n 5    # Generate 5 keys production
"""
import argparse
import secrets


def generate_api_key(env: str = "dev", length: int = 32) -> str:
    """Generate API key yang aman secara kriptografis.
    
    Args:
        env: Environment ('dev' atau 'live')
        length: Panjang token (default: 32 bytes = ~43 chars base64)
        
    Returns:
        API key dengan format: sj_{env}_{random_token}
    """
    prefix = f"sj_{env}_"
    token = secrets.token_urlsafe(length)
    return prefix + token


def main():
    parser = argparse.ArgumentParser(
        description="Generate API key yang aman untuk Sambal Joelid AI Service",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python scripts/generate_api_key.py
  python scripts/generate_api_key.py --env live
  python scripts/generate_api_key.py --count 3
  python scripts/generate_api_key.py --env live --count 5 --label
        """
    )
    parser.add_argument(
        "--env",
        choices=["dev", "live"],
        default="dev",
        help="Environment: 'dev' untuk development/staging, 'live' untuk production (default: dev)"
    )
    parser.add_argument(
        "-n", "--count",
        type=int,
        default=1,
        help="Jumlah key yang akan di-generate (default: 1)"
    )
    parser.add_argument(
        "--label",
        action="store_true",
        help="Tambahkan label placeholder untuk format API_KEYS"
    )
    parser.add_argument(
        "--length",
        type=int,
        default=32,
        help="Panjang token dalam bytes (default: 32)"
    )
    
    args = parser.parse_args()
    
    print(f"\n{'='*70}")
    print(f"Generated API Key{'s' if args.count > 1 else ''} ({args.env.upper()} environment)")
    print(f"{'='*70}\n")
    
    keys = []
    for i in range(args.count):
        key = generate_api_key(env=args.env, length=args.length)
        keys.append(key)
        
        if args.label:
            label = f"user{i+1}" if args.count > 1 else "myapp"
            print(f"{label}:{key}")
        else:
            print(key)
    
    print(f"\n{'='*70}")
    
    # Instruksi penggunaan
    if args.count == 1:
        print("\nUntuk single key, set environment variable:")
        print(f"  export API_KEY='{keys[0]}'")
        print(f"  # atau di .env: API_KEY={keys[0]}")
    else:
        print("\nUntuk multi-key, set environment variable:")
        if args.label:
            multi_key = ",".join([f"user{i+1}:{k}" for i, k in enumerate(keys)])
        else:
            multi_key = ",".join(keys)
        print(f"  export API_KEYS='{multi_key}'")
        print(f"  # atau di .env: API_KEYS={multi_key}")
    
    print("\n⚠️  PENTING: Simpan key ini dengan aman!")
    print("   - Jangan commit ke git")
    print("   - Jangan log atau print di production")
    print("   - Gunakan secret manager untuk deployment")
    print(f"{'='*70}\n")


if __name__ == "__main__":
    main()
