from abc import ABC, abstractmethod
from typing import Any, Dict

class MigrationTool(ABC):
    """Base class for migration tools."""

    @abstractmethod
    def convert(self, source: Any) -> Dict[str, Any]:
        """
        Convert source configuration to Quivra configuration dictionary.
        
        Args:
            source: Source configuration (file path, dict, etc.)
            
        Returns:
            Dict representing the Quivra YAML configuration.
        """
        pass
