import os
import pytest
from quivra.resources import ManagedTempFile, ManagedTempDir, cleanup_registry

class TestManagedFiles:
    def setup_method(self):
        cleanup_registry._scopes = [{}]
        cleanup_registry._is_cleaning = False

    def test_managed_temp_file(self):
        with ManagedTempFile(mode='w') as tmp:
            tmp.write("hello")
            tmp.flush()
            path = tmp.path
            assert os.path.exists(path)
            with open(path, 'r') as f:
                assert f.read() == "hello"
                
        # Should be deleted after exit
        assert not os.path.exists(path)

    def test_managed_temp_file_no_delete(self):
        path = ""
        with ManagedTempFile(mode='w', delete=False) as tmp:
            path = tmp.path
            
        assert os.path.exists(path)
        os.remove(path) # Clean up manually since we disabled it

    def test_managed_temp_dir(self):
        with ManagedTempDir() as tmpdir:
            path = tmpdir.path
            assert os.path.isdir(path)
            # Create a file inside
            with open(os.path.join(path, "test.txt"), "w") as f:
                f.write("content")
                
        # Should be removed recursively
        assert not os.path.exists(path)

    def test_cleanup_on_registry_action(self):
        tmp = ManagedTempFile()
        path = tmp.path
        
        # Simulate cleanup_registry cleanup
        cleanup_registry.cleanup_all()
        
        assert not os.path.exists(path)
        # Verify it handles double cleanup gracefully
        tmp.cleanup()
