import os
from pathlib import Path

def remove_csv_files(directory):
    """Remove all .csv files from the specified directory."""
    path = Path(directory)
    for csv_file in path.glob("*.csv", case_sensitive=False):
        csv_file.unlink()
        print(f"Removed: {csv_file}")

if __name__ == "__main__":
    remove_csv_files("inbound")
    remove_csv_files("working")
    remove_csv_files("outbound")
    print("Cleanup complete.")
