from pathlib import Path

path = Path("src/quivra/resources.py")
content = path.read_text()

# Add logging to cleanup execution
new_content = content.replace(
    'logger.debug(f"Executing cleanup task: {self.name}")',
    'logger.info(f"EXECUTING CLEANUP: {self.name}")'
)

new_content = new_content.replace(
    'self.callback()',
    'logger.info(f"Callback start for {self.name}"); self.callback(); logger.info(f"Callback done for {self.name}")'
)

path.write_text(new_content)
