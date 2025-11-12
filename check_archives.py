#!/usr/bin/env python3
"""
Quick script to check what's available in Wayback Machine for a domain.
"""

import sys
from waybackpy import WaybackMachineCDXServerAPI


def check_domain_archives(domain):
    """Check what archives exist for a domain."""
    if domain.startswith('http://') or domain.startswith('https://'):
        domain = domain.replace('https://', '').replace('http://', '')

    base_url = f"https://{domain}"

    print(f"Checking Wayback Machine archives for {domain}...")
    print("=" * 60)

    try:
        # Check base URL
        cdx = WaybackMachineCDXServerAPI(base_url, user_agent="WordPress Recovery Tool")
        snapshots = list(cdx.snapshots())

        if snapshots:
            print(f"\nFound {len(snapshots)} snapshots of the homepage")
            print(f"Oldest: {snapshots[0].datetime_timestamp}")
            print(f"Newest: {snapshots[-1].datetime_timestamp}")
            print(f"\nFirst few snapshots:")
            for snapshot in snapshots[:5]:
                print(f"  - {snapshot.datetime_timestamp}: {snapshot.archive_url}")
        else:
            print(f"\nNo snapshots found for {base_url}")
            print("This domain may not be archived in the Wayback Machine.")
            return

        # Try to check a wildcard pattern for subpages
        print(f"\nChecking for archived subpages...")
        wildcard_url = f"{base_url}/*"
        cdx_wild = WaybackMachineCDXServerAPI(wildcard_url, user_agent="WordPress Recovery Tool")

        try:
            # Get just first 10 to see what's there
            count = 0
            urls_seen = set()
            for snapshot in cdx_wild.snapshots():
                url = snapshot.original.replace('https://', '').replace('http://', '')
                if url not in urls_seen and url != domain and url != domain + '/':
                    urls_seen.add(url)
                    count += 1
                    if count <= 10:
                        print(f"  - {url}")
                if count >= 100:  # Don't process too many
                    break

            if count > 10:
                print(f"  ... and {count - 10} more URLs")

            if count == 0:
                print("  No subpages found - only the homepage is archived.")
                print("\n⚠️  This means individual posts cannot be recovered.")
                print("   Only the homepage content can be extracted.")
        except Exception as e:
            print(f"  Error checking subpages: {e}")

    except Exception as e:
        print(f"Error: {e}")
        return


if __name__ == '__main__':
    if len(sys.argv) != 2:
        print("Usage: python check_archives.py <domain>")
        print("Example: python check_archives.py echoesof1930s.com")
        sys.exit(1)

    check_domain_archives(sys.argv[1])
