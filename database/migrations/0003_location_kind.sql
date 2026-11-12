-- Locations are either Proton prefixes (discovered) or plain folders the user added.
ALTER TABLE proton_prefixes ADD COLUMN kind TEXT NOT NULL DEFAULT 'proton';
