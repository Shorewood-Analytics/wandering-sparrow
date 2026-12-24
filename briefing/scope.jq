# Separate, source-specific morning-brief eligibility; never decides from rank,
# bulk or provider importance. All output is candidate evidence, never sendable.
include "digest-lib";
def prefixok: type=="string" and length>0 and textok(300) and (test("^\\s|\\s$")|not);
def prefixes: type=="array" and length<=64 and all(.[];prefixok);
def sourceok:
  type=="object" and (keys==["care_subject_prefixes","exclude_subject_prefixes","sender"])
  and (.sender|addr) and (.care_subject_prefixes|prefixes and length>0)
  and (.exclude_subject_prefixes|prefixes);
def starts($list;$subject):
  any($list[]; . as $p | $subject|ascii_downcase|startswith($p|ascii_downcase));
def result:
  .rules.sources as $sources
  | if ($sources|type)!="array" or ($sources|length)<1 or ($sources|length)>128
      or (all($sources[];sourceok)|not)
      or ([$sources[].sender|ascii_downcase]|unique|length)!=($sources|length)
    then error("invalid scope configuration") else . end
  | if (.messages|type)!="array" or (.messages|length)>512 or (all(.messages[];valid)|not)
    then error("invalid normalized message") else . end
  | .messages
  # The same mailbox identity cannot describe two different source messages.
  | group_by(.id)
  | map(if (map({sender:(.sender|ascii_downcase),subject,preview,epoch,copy_fingerprint})|unique|length)!=1
        then error("conflicting source identity")
        else .[0] end)
  | group_by(if .copy_fingerprint!=null then "sha256:"+.copy_fingerprint else "uid:"+.id end)
  | map(if .[0].copy_fingerprint!=null and (map({sender:(.sender|ascii_downcase),subject,preview})|unique|length)!=1
        then error("conflicting exact-copy evidence")
        else (map(.id)|unique) as $ids | (sort_by([-.epoch,.id])|.[0])+{source_ids:$ids} end)
  | sort_by([-.epoch,.id])
  | map(. as $m | ($m.sender|ascii_downcase) as $sender
    | ($m.subject|ltrimstr("[Unverified] ")) as $subject
    | ([$sources[]|select((.sender|ascii_downcase)==$sender)]|.[0]) as $source
    | (if $source==null then {status:"excluded",reason:"sender_out_of_scope"}
       else (starts($source.care_subject_prefixes;$subject)) as $care
       | (starts($source.exclude_subject_prefixes;$subject)) as $exclude
       | if $care and $exclude then {status:"needs_review",reason:"overlapping_subject_rules"}
         elif $exclude then {status:"excluded",reason:"explicit_noncare_subject"}
         elif $care then {status:"care_candidate",reason:"configured_care_notice"}
         else {status:"needs_review",reason:"unrecognized_in_scope_subject"} end
       end) as $decision
    | ({id,source_ids,epoch,sender_authentication:"not_verified"}+$decision)
      + (if $decision.status=="excluded" then {} else {sender,subject,preview} end))
  | {care_candidates:[.[]|select(.status=="care_candidate")],
     needs_review:[.[]|select(.status=="needs_review")],
     excluded:[.[]|select(.status=="excluded")],
     authorization:"offline_candidates_only"};
if length!=1 then error("exactly one normalized scope envelope required") else .[0]|result end
