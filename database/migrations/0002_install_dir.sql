-- Where the game itself is installed (Steam installdir or the shortcut's exe folder).
ALTER TABLE proton_prefixes ADD COLUMN install_dir TEXT;
