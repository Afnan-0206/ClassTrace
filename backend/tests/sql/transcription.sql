GRANT USAGE ON SCHEMA public TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO service_role;
INSERT INTO lectures(id,title,filename,audio_url,duration_seconds,status)
VALUES ('11111111-1111-1111-1111-111111111111','Fixture','fixture.wav','/fixture.wav',3,'PROCESSING');
DO $$
DECLARE
  lecture uuid := '11111111-1111-1111-1111-111111111111';
  id1 uuid := '22222222-2222-2222-2222-222222222222';
  id2 uuid := '33333333-3333-3333-3333-333333333333';
  embedding jsonb := (SELECT jsonb_agg(0) FROM generate_series(1,384));
  segment jsonb;
BEGIN
  IF has_function_privilege('anon','public.complete_lecture_transcription(uuid,jsonb)','EXECUTE')
     OR has_function_privilege('authenticated','public.complete_lecture_transcription(uuid,jsonb)','EXECUTE')
  THEN RAISE EXCEPTION 'Public write RPC exposed'; END IF;
  IF NOT has_function_privilege('service_role','public.complete_lecture_transcription(uuid,jsonb)','EXECUTE')
  THEN RAISE EXCEPTION 'Service role cannot execute'; END IF;
  segment := jsonb_build_object('id',id1,'start_time',0,'end_time',1,'transcript','Synthetic source text','speaker','Unknown','sequence_order',0,'embedding',embedding);
  IF complete_lecture_transcription(lecture,jsonb_build_array(segment)) <> 1 THEN RAISE EXCEPTION 'Completion count mismatch'; END IF;
  IF (SELECT status FROM lectures WHERE id=lecture) <> 'COMPLETED' OR
     (SELECT count(*) FROM transcript_segments WHERE lecture_id=lecture) <> 1 OR
     (SELECT count(*) FROM lecture_embeddings WHERE lecture_id=lecture) <> 1
     THEN RAISE EXCEPTION 'Source or index missing'; END IF;
  segment := jsonb_set(segment,'{id}',to_jsonb(id2));
  IF complete_lecture_transcription(lecture,jsonb_build_array(segment)) <> 1 THEN RAISE EXCEPTION 'Retry count mismatch'; END IF;
  IF EXISTS(SELECT 1 FROM transcript_segments WHERE id=id1) OR (SELECT count(*) FROM transcript_segments WHERE lecture_id=lecture)<>1 THEN RAISE EXCEPTION 'Duplicate segments'; END IF;
  BEGIN
    PERFORM complete_lecture_transcription(lecture,jsonb_build_array(jsonb_set(segment,'{embedding}','[0]'::jsonb)));
    RAISE EXCEPTION 'Invalid embeddings incorrectly accepted';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM='Invalid embeddings incorrectly accepted' THEN RAISE; END IF;
  END;
  IF NOT EXISTS(SELECT 1 FROM transcript_segments WHERE id=id2) OR
     NOT EXISTS(SELECT 1 FROM lecture_embeddings WHERE segment_id=id2) OR
     (SELECT status FROM lectures WHERE id=lecture)<>'COMPLETED'
  THEN RAISE EXCEPTION 'Invalid replacement destroyed existing source evidence'; END IF;
END $$;
