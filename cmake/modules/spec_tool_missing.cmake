# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

# spec_tool_missing(<tool> <how to provide it>)
#
# Stop the configure step with a message that names the tool and says how
# to provide it. The tool check does not test versions or hashes.
function(spec_tool_missing tool how)
  message(FATAL_ERROR
    "Required tool not found: ${tool}\n"
    "How to provide it: ${how}\n"
    "This check does not test versions. The version pins and the hashes "
    "are in the probatrix experiments.")
endfunction()
