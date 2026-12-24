include "digest-lib";
if length!=1 or ($cfg|length)!=1 then error("exactly one classifier envelope and private rules object required")
else .[0]|.rules=$cfg[0]|classify_digest end
