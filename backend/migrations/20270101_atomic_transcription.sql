-- Apply after the base schema, only in a reviewed test/production deployment.
-- Invoker rights plus restricted EXECUTE: no public RPC can write transcripts.
ALTER TABLE public.lectures DROP CONSTRAINT IF EXISTS lectures_status_check;
ALTER TABLE public.lectures ADD CONSTRAINT lectures_status_check CHECK (status IN ('PENDING','RECORDED','PROCESSING','COMPLETED','FAILED'));
CREATE OR REPLACE FUNCTION public.complete_lecture_transcription(
  p_lecture_id uuid, p_segments jsonb
) RETURNS integer
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, extensions
AS $$
DECLARE
  seg record;
  written integer := 0;
  lecture_duration numeric;
BEGIN
  IF p_segments IS NULL OR jsonb_typeof(p_segments) <> 'array' OR jsonb_array_length(p_segments) < 1
     OR jsonb_array_length(p_segments) > 5000 THEN
    RAISE EXCEPTION 'Invalid transcript segment count';
  END IF;
  SELECT duration_seconds INTO lecture_duration FROM public.lectures WHERE id=p_lecture_id FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Lecture not found'; END IF;
  DELETE FROM public.lecture_embeddings WHERE lecture_id=p_lecture_id;
  DELETE FROM public.transcript_segments WHERE lecture_id=p_lecture_id;
  FOR seg IN SELECT * FROM jsonb_to_recordset(p_segments) AS item(
      id uuid, start_time numeric, end_time numeric, transcript text,
      speaker text, sequence_order integer, embedding jsonb
    )
  LOOP
    IF seg.start_time IS NULL OR seg.end_time IS NULL OR seg.start_time < 0 OR seg.end_time <= seg.start_time OR seg.end_time > lecture_duration + 0.05
       OR seg.transcript IS NULL OR length(trim(seg.transcript))=0
       OR (seg.transcript LIKE 'Live lecture recording of %' AND seg.transcript LIKE '%. Audio captured and stored successfully.')
       OR seg.embedding IS NULL OR jsonb_typeof(seg.embedding) <> 'array' OR jsonb_array_length(seg.embedding) <> 384 THEN
      RAISE EXCEPTION 'Invalid source transcript';
    END IF;
    INSERT INTO public.transcript_segments (id,lecture_id,start_time,end_time,transcript,speaker,sequence_order)
      VALUES(seg.id,p_lecture_id,seg.start_time,seg.end_time,seg.transcript,seg.speaker,seg.sequence_order);
    INSERT INTO public.lecture_embeddings (segment_id,lecture_id,embedding)
      VALUES(seg.id,p_lecture_id,seg.embedding::text::vector(384));
    written := written+1;
  END LOOP;
  UPDATE public.lectures SET status='COMPLETED',error_message=NULL,updated_at=clock_timestamp() WHERE id=p_lecture_id;
  RETURN written;
END;
$$;
REVOKE ALL ON FUNCTION public.complete_lecture_transcription(uuid,jsonb) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.complete_lecture_transcription(uuid,jsonb) TO service_role;
