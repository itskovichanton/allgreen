-- A link card can be labeled without naming an author.
ALTER TABLE nodes ALTER COLUMN author DROP NOT NULL;
