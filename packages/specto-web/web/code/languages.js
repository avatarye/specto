/* The languages the code view (ADR 0036) highlights that Monaco ships no grammar for:
 * GLSL, HLSL, TOML, Makefile, CMake, unified diffs, USDA and logs. Small Monarch
 * tokenizers, enough to colour keywords, types, comments, strings and numbers; the ids
 * match specto_app.views.code_lang.CUSTOM_LANGUAGES. Call
 * SpectoCodeLanguages.register(monaco) once after Monaco loads. */
(function () {
  "use strict";

  const C_COMMENTS = [
    [/\/\/.*$/, "comment"],
    [/\/\*/, "comment", "@comment"],
  ];
  const C_BLOCK = {
    comment: [
      [/[^/*]+/, "comment"],
      [/\*\//, "comment", "@pop"],
      [/[/*]/, "comment"],
    ],
  };
  const NUMBERS = [
    [/0[xX][0-9a-fA-F]+[uUlL]*/, "number.hex"],
    [/\d*\.\d+([eE][-+]?\d+)?[fFhHlL]?/, "number.float"],
    [/\d+\.?([eE][-+]?\d+)?[fFhHlLuU]*/, "number"],
  ];

  /* a C-family shading language: keywords, types (with vector / matrix sizes), builtins */
  function shader(keywords, types, builtins) {
    return {
      keywords: keywords,
      types: types,
      builtins: builtins,
      tokenizer: {
        root: [
          [/^\s*#\s*\w+/, "keyword.directive"],
          ...C_COMMENTS,
          [/\[\[?\w+(\(.*?\))?\]?\]/, "annotation"],
          [/[a-zA-Z_]\w*/, { cases: { "@keywords": "keyword", "@types": "type", "@builtins": "predefined", "@default": "identifier" } }],
          ...NUMBERS,
          [/"([^"\\]|\\.)*"/, "string"],
          [/[{}()[\]]/, "@brackets"],
          [/[;,.]/, "delimiter"],
          [/[=><!~?:&|+\-*/^%]+/, "operator"],
        ],
        ...C_BLOCK,
      },
    };
  }

  function sized(bases, sizes) {
    const out = [];
    bases.forEach(function (b) { sizes.forEach(function (s) { out.push(b + s); }); });
    return out;
  }

  const GLSL = shader(
    ["attribute", "const", "uniform", "varying", "buffer", "shared", "coherent", "volatile", "restrict",
     "readonly", "writeonly", "layout", "centroid", "flat", "smooth", "noperspective", "patch", "sample",
     "break", "continue", "do", "for", "while", "switch", "case", "default", "if", "else", "subroutine",
     "in", "out", "inout", "true", "false", "invariant", "precise", "discard", "return", "lowp",
     "mediump", "highp", "precision", "struct", "demote", "terminateInvocation"],
    ["void", "bool", "int", "uint", "float", "double", "atomic_uint", "accelerationStructureEXT",
     "rayQueryEXT", ...sized(["vec", "ivec", "uvec", "bvec", "dvec", "mat", "dmat"], ["2", "3", "4"]),
     ...sized(["mat"], ["2x2", "2x3", "2x4", "3x2", "3x3", "3x4", "4x2", "4x3", "4x4"]),
     ...sized(["sampler", "isampler", "usampler", "image", "iimage", "uimage", "texture"],
       ["1D", "2D", "3D", "Cube", "2DRect", "1DArray", "2DArray", "CubeArray", "Buffer", "2DMS", "2DMSArray"]),
     "sampler2DShadow", "samplerCubeShadow", "sampler2DArrayShadow", "sampler", "samplerShadow"],
    ["gl_Position", "gl_FragCoord", "gl_FragDepth", "gl_VertexID", "gl_InstanceID", "gl_VertexIndex",
     "gl_InstanceIndex", "gl_GlobalInvocationID", "gl_LocalInvocationID", "gl_WorkGroupID",
     "gl_LocalInvocationIndex", "gl_FrontFacing", "gl_PointCoord", "gl_PointSize", "gl_ClipDistance",
     "texture", "textureLod", "texelFetch", "imageLoad", "imageStore", "mix", "clamp", "smoothstep",
     "step", "dot", "cross", "normalize", "length", "distance", "reflect", "refract", "pow", "exp",
     "log", "sqrt", "inversesqrt", "abs", "sign", "floor", "ceil", "fract", "mod", "min", "max",
     "sin", "cos", "tan", "asin", "acos", "atan", "dFdx", "dFdy", "fwidth", "transpose", "inverse",
     "barrier", "memoryBarrier", "traceRayEXT", "reportIntersectionEXT"]
  );

  const HLSL_SCALARS = ["bool", "int", "uint", "dword", "half", "float", "double", "min16float",
    "min10float", "min16int", "min12int", "min16uint", "int16_t", "uint16_t", "int64_t", "uint64_t",
    "float16_t", "float32_t", "float64_t"];
  const HLSL = shader(
    ["cbuffer", "tbuffer", "struct", "class", "interface", "namespace", "typedef", "static", "const",
     "uniform", "extern", "volatile", "inline", "precise", "groupshared", "shared", "nointerpolation",
     "linear", "centroid", "noperspective", "sample", "in", "out", "inout", "row_major",
     "column_major", "register", "packoffset", "if", "else", "for", "while", "do", "switch", "case",
     "default", "break", "continue", "return", "discard", "true", "false", "template", "typename",
     "export", "payload", "vertices", "indices", "primitives"],
    ["void", "vector", "matrix", "string", "SamplerState", "SamplerComparisonState", "sampler",
     "RaytracingAccelerationStructure", "RayDesc", "BuiltInTriangleIntersectionAttributes",
     ...HLSL_SCALARS, ...sized(HLSL_SCALARS, ["1", "2", "3", "4"]),
     ...sized(HLSL_SCALARS, ["2x2", "2x3", "2x4", "3x2", "3x3", "3x4", "4x2", "4x3", "4x4"]),
     ...sized(["Texture", "RWTexture"], ["1D", "1DArray", "2D", "2DArray", "2DMS", "2DMSArray", "3D", "Cube", "CubeArray"]),
     "Buffer", "RWBuffer", "StructuredBuffer", "RWStructuredBuffer", "ByteAddressBuffer",
     "RWByteAddressBuffer", "AppendStructuredBuffer", "ConsumeStructuredBuffer", "ConstantBuffer",
     "InputPatch", "OutputPatch", "TriangleStream", "LineStream", "PointStream"],
    ["mul", "dot", "cross", "normalize", "length", "distance", "lerp", "saturate", "clamp",
     "smoothstep", "step", "pow", "exp", "exp2", "log", "log2", "sqrt", "rsqrt", "abs", "sign",
     "floor", "ceil", "frac", "fmod", "min", "max", "sin", "cos", "tan", "asin", "acos", "atan",
     "atan2", "ddx", "ddy", "fwidth", "transpose", "determinant", "reflect", "refract", "clip",
     "Sample", "SampleLevel", "SampleGrad", "SampleCmp", "Load", "Store", "GetDimensions",
     "InterlockedAdd", "GroupMemoryBarrierWithGroupSync", "TraceRay", "ReportHit", "WaveActiveSum",
     "asuint", "asfloat", "asint", "f16tof32", "f32tof16"]
  );

  const TOML = {
    tokenizer: {
      root: [
        [/#.*$/, "comment"],
        [/^\s*\[\[[^\]]*\]\]/, "type"],
        [/^\s*\[[^\]]*\]/, "type"],
        [/[A-Za-z0-9_\-.]+(?=\s*=)/, "key"],
        [/"""/, "string", "@mlstring"],
        [/'''/, "string", "@mlliteral"],
        [/"([^"\\]|\\.)*"/, "string"],
        [/'[^']*'/, "string"],
        [/\b(true|false)\b/, "keyword"],
        [/\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})?)?/, "number"],
        [/[+-]?(0x[0-9a-fA-F_]+|0o[0-7_]+|0b[01_]+|inf|nan|\d[\d_]*(\.[\d_]+)?([eE][+-]?\d+)?)/, "number"],
        [/[{}[\]]/, "@brackets"],
        [/[=,.]/, "delimiter"],
      ],
      mlstring: [[/"""/, "string", "@pop"], [/./, "string"]],
      mlliteral: [[/'''/, "string", "@pop"], [/./, "string"]],
    },
  };

  const MAKEFILE = {
    tokenizer: {
      root: [
        [/#.*$/, "comment"],
        [/^\s*(ifeq|ifneq|ifdef|ifndef|else|endif|include|-include|sinclude|define|endef|export|unexport|override|vpath)\b/, "keyword"],
        [/^\.[A-Z]+(?=\s*:)/, "keyword"],
        [/^[^\s:#=][^:#=]*?(?=\s*::?(?!=))/, "type"],
        [/^[A-Za-z_][\w.]*(?=\s*(\?|:|::|\+|!)?=)/, "variable"],
        [/\$[@<^?*+%|]/, "variable.predefined"],
        [/\$[({]/, "variable", "@ref"],
        [/"([^"\\]|\\.)*"/, "string"],
        [/'[^']*'/, "string"],
        [/(\?|:|::|\+|!)?=/, "operator"],
      ],
      ref: [
        [/[)}]/, "variable", "@pop"],
        [/\$[({]/, "variable", "@push"],
        [/\b(subst|patsubst|strip|findstring|filter|filter-out|sort|word|wordlist|words|firstword|lastword|dir|notdir|suffix|basename|addsuffix|addprefix|join|wildcard|realpath|abspath|if|or|and|foreach|call|value|eval|origin|flavor|shell|error|warning|info)\b/, "predefined"],
        [/[^$)}\s]+/, "variable"],
        [/\s+/, ""],
      ],
    },
  };

  const CMAKE = {
    ignoreCase: true,
    keywords: ["if", "elseif", "else", "endif", "foreach", "endforeach", "while", "endwhile",
      "function", "endfunction", "macro", "endmacro", "return", "break", "continue", "block", "endblock"],
    tokenizer: {
      root: [
        [/#\[\[/, "comment", "@bracketComment"],
        [/#.*$/, "comment"],
        [/[A-Za-z_]\w*(?=\s*\()/, { cases: { "@keywords": "keyword", "@default": "predefined" } }],
        [/\$\{/, "variable", "@ref"],
        [/\$(ENV|CACHE)\{[^}]*\}/, "variable"],
        [/"/, "string", "@string"],
        [/\b[A-Z][A-Z0-9_]{2,}\b/, "constant"],
        [/\b(ON|OFF|TRUE|FALSE|YES|NO)\b/, "keyword"],
        [/[()]/, "@brackets"],
        [/\d+(\.\d+)*/, "number"],
      ],
      ref: [[/\}/, "variable", "@pop"], [/\$\{/, "variable", "@push"], [/[^}$]+/, "variable"]],
      string: [[/\$\{/, "variable", "@ref"], [/\\./, "string.escape"], [/"/, "string", "@pop"], [/[^"\\$]+/, "string"], [/\$/, "string"]],
      bracketComment: [[/\]\]/, "comment", "@pop"], [/./, "comment"]],
    },
  };

  const DIFF = {
    tokenizer: {
      root: [
        [/^(diff|index|similarity|rename|deleted file|new file|old mode|new mode|Binary files).*$/, "meta.diff.header"],
        [/^(---|\+\+\+) .*$/, "meta.diff.file"],
        [/^@@.*@@.*$/, "meta.diff.range"],
        [/^\+.*$/, "inserted"],
        [/^-.*$/, "deleted"],
        [/^\\ No newline.*$/, "comment"],
        [/^.*$/, ""],
      ],
    },
  };

  /* OpenUSD's text layer format: specifiers, types, metadata, paths, asset references */
  const USDA = {
    keywords: ["def", "over", "class", "variantSet", "variants", "uniform", "custom", "prepend",
      "append", "add", "delete", "reorder", "rel", "inherits", "specializes", "references",
      "payload", "subLayers", "kind", "instanceable", "active", "hidden", "None", "true", "false"],
    types: ["bool", "uchar", "int", "uint", "int64", "uint64", "half", "float", "double", "timecode",
      "string", "token", "asset", "opaque", "matrix2d", "matrix3d", "matrix4d", "quatd", "quatf",
      "quath", "double2", "double3", "double4", "float2", "float3", "float4", "half2", "half3",
      "half4", "int2", "int3", "int4", "point3d", "point3f", "point3h", "normal3d", "normal3f",
      "normal3h", "vector3d", "vector3f", "vector3h", "color3d", "color3f", "color3h", "color4d",
      "color4f", "color4h", "frame4d", "texCoord2d", "texCoord2f", "texCoord2h", "texCoord3d",
      "texCoord3f", "texCoord3h", "dictionary"],
    tokenizer: {
      root: [
        [/^#usda.*$/, "keyword.directive"],
        [/#.*$/, "comment"],
        [/@@@/, "string.link", "@tripleAsset"],
        [/@[^@\n]*@/, "string.link"],
        [/<[^>\n]*>/, "type.identifier"],
        [/"""/, "string", "@mlstring"],
        [/"([^"\\]|\\.)*"/, "string"],
        [/'([^'\\]|\\.)*'/, "string"],
        [/[A-Za-z_][\w]*(:[A-Za-z_]\w*)*/, { cases: { "@keywords": "keyword", "@types": "type", "@default": "identifier" } }],
        [/[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?/, "number"],
        [/[{}()[\]]/, "@brackets"],
        [/[=,;.]/, "delimiter"],
      ],
      tripleAsset: [[/@@@/, "string.link", "@pop"], [/./, "string.link"]],
      mlstring: [[/"""/, "string", "@pop"], [/./, "string"]],
    },
  };

  /* a run's log: levels, timestamps, the run's own [OK] / [WARN] / [ERROR] marks */
  const LOG = {
    tokenizer: {
      root: [
        [/\b(ERROR|FATAL|CRITICAL|FAIL(ED)?|PANIC|Traceback)\b|\[ERROR\]/, "log.error"],
        [/\b(WARN(ING)?)\b|\[WARN\]/, "log.warn"],
        [/\b(INFO|NOTICE)\b|\[OK\]/, "log.info"],
        [/\b(DEBUG|TRACE|VERBOSE)\b/, "log.debug"],
        [/\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}([.,]\d+)?(Z|[+-]\d{2}:?\d{2})?/, "log.date"],
        [/\b\d{2}:\d{2}:\d{2}([.,]\d+)?\b/, "log.date"],
        [/"([^"\\]|\\.)*"/, "string"],
        [/\b0x[0-9a-fA-F]+\b|\b\d+(\.\d+)?\b/, "number"],
      ],
    },
  };

  const BRACES = { comments: { lineComment: "//", blockComment: ["/*", "*/"] },
    brackets: [["{", "}"], ["[", "]"], ["(", ")"]],
    autoClosingPairs: [] };
  const HASH = { comments: { lineComment: "#" }, brackets: [["{", "}"], ["[", "]"], ["(", ")"]] };

  const LANGUAGES = {
    glsl: { grammar: GLSL, config: BRACES },
    hlsl: { grammar: HLSL, config: BRACES },
    toml: { grammar: TOML, config: HASH },
    makefile: { grammar: MAKEFILE, config: HASH },
    cmake: { grammar: CMAKE, config: HASH },
    diff: { grammar: DIFF, config: {} },
    usda: { grammar: USDA, config: HASH },
    log: { grammar: LOG, config: {} },
  };

  let registered = false;
  /** Register the languages above with `monaco` (once). */
  function register(monaco) {
    if (registered) return;
    registered = true;
    const known = new Set(monaco.languages.getLanguages().map(function (l) { return l.id; }));
    Object.keys(LANGUAGES).forEach(function (id) {
      if (known.has(id)) return;   // a later Monaco that ships it wins
      monaco.languages.register({ id: id });
      monaco.languages.setMonarchTokensProvider(id, LANGUAGES[id].grammar);
      monaco.languages.setLanguageConfiguration(id, LANGUAGES[id].config);
    });
  }

  window.SpectoCodeLanguages = { register: register, ids: Object.keys(LANGUAGES) };
})();
