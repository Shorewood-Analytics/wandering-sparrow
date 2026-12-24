include "digest-lib";
if length!=1 or ($cfg|length)!=1 then error("exactly one digest envelope and private rules object required")
else .[0]|.rules=$cfg[0]|rank_digest end
