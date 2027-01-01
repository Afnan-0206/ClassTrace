DO $$
DECLARE fixture uuid := '11111111-1111-1111-1111-111111111111';
BEGIN
  IF has_table_privilege('anon','public.lectures','SELECT') OR has_table_privilege('authenticated','public.transcript_segments','SELECT')
     OR has_table_privilege('anon','public.lecture_embeddings','SELECT') OR has_table_privilege('authenticated','public.processing_jobs','SELECT')
  THEN RAISE EXCEPTION 'Public direct read permissions remain'; END IF;
  IF EXISTS(SELECT 1 FROM pg_policies WHERE schemaname='public' AND tablename IN ('lectures','transcript_segments','lecture_embeddings','processing_jobs') AND policyname LIKE 'Allow public read access%')
  THEN RAISE EXCEPTION 'Legacy public read policy remains'; END IF;
  IF has_function_privilege('anon','public.match_transcript_segments(vector,double precision,integer,uuid)','EXECUTE')
     OR has_function_privilege('authenticated','public.match_transcript_segments(vector,double precision,integer,uuid)','EXECUTE')
  THEN RAISE EXCEPTION 'Public semantic search RPC remains'; END IF;
  IF NOT has_table_privilege('service_role','public.lectures','SELECT') THEN RAISE EXCEPTION 'Service role lacks access'; END IF;
  IF (SELECT owner_id FROM lectures WHERE id=fixture) IS NOT NULL THEN RAISE EXCEPTION 'Existing recording was silently assigned to an owner'; END IF;
END $$;
