"""Port of upstream temml's ``src/functions/tag.js``.

``build_mathml`` does a tag's work, so that the tag can be pulled out of the parse tree and
wrapped around the outer node.
"""

from pydefuddle.temml.define import define_function

define_function([], {"numArgs": 0}, None, None, "tag")
