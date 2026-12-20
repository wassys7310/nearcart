"""Makes a database backup in the backups folder: python backup.py"""
from app import create_app
from app.services import backup_service

if __name__ == "__main__":
    with create_app().app_context():
        name = backup_service.create()
    print(f"Saved backups/{name}" if name else "Only SQLite is backed up here. Use mysqldump for MySQL.")
