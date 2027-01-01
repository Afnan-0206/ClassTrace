-- Apply only in a dedicated private single-owner project after review.
-- Existing rows remain owner_id NULL: never assume they belong to the new operator.
ALTER TABLE public.lectures ADD COLUMN IF NOT EXISTS owner_id uuid;
ALTER TABLE public.lectures ADD COLUMN IF NOT EXISTS consent_recorded_at timestamptz;
ALTER TABLE public.lectures ADD COLUMN IF NOT EXISTS provider_submitted boolean NOT NULL DEFAULT false;
CREATE INDEX IF NOT EXISTS idx_lectures_owner_id ON public.lectures(owner_id);
DROP POLICY IF EXISTS "Allow public read access to lectures" ON public.lectures;
DROP POLICY IF EXISTS "Allow public read access to segments" ON public.transcript_segments;
DROP POLICY IF EXISTS "Allow public read access to embeddings" ON public.lecture_embeddings;
DROP POLICY IF EXISTS "Allow public read access to processing jobs" ON public.processing_jobs;
REVOKE ALL ON public.lectures,public.transcript_segments,public.lecture_embeddings,public.processing_jobs
  FROM PUBLIC,anon,authenticated;
REVOKE ALL ON FUNCTION public.match_transcript_segments(vector,float,integer,uuid)
  FROM PUBLIC,anon,authenticated;
GRANT SELECT,INSERT,UPDATE,DELETE ON public.lectures,public.transcript_segments,public.lecture_embeddings,public.processing_jobs
  TO service_role;
