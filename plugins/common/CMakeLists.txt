foreach(probe IN ITEMS a b)
    set(target "es-queue-probe-${probe}")
    add_commonlibsse_plugin(${target}
        NAME "${target}"
        VERSION 1.0.0
        USE_ADDRESS_LIBRARY
        SOURCES tests/MainThreadQueueProbe.cpp)
    set_target_properties(${target} PROPERTIES EXCLUDE_FROM_ALL TRUE)
    target_include_directories(${target} PRIVATE include)
    target_precompile_headers(${target} PRIVATE include/PCH.h)
    target_compile_options(${target} PRIVATE /W4 /permissive- /utf-8 /EHsc)
    target_compile_definitions(${target} PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN _DISABLE_CONSTEXPR_MUTEX_CONSTRUCTOR)
endforeach()
