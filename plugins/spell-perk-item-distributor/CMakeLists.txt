es_add_plugin(spell-perk-item-distributor
	NAME "Spell Perk Item Distributor"
	PLUGIN_NAME "powerofthree's Spell Perk Distributor"
	AUTHOR "powerofthree"
	OUTPUT "po3_SpellPerkItemDistributor"
	VERSION 4.4.0
	SOURCES src/main.cpp src/parser.cpp)

add_executable(spid-parser-check EXCLUDE_FROM_ALL tests/parser_dump.cpp src/parser.cpp)
target_link_libraries(spid-parser-check PRIVATE CommonLibSSE::CommonLibSSE)
target_include_directories(spid-parser-check PRIVATE src "${SIMPLEINI_INCLUDE_DIRS}")
target_precompile_headers(spid-parser-check PRIVATE "${PROJECT_SOURCE_DIR}/common/include/PCH.h")
target_compile_options(spid-parser-check PRIVATE /W4 /WX /permissive- /Zc:preprocessor /utf-8 /EHsc)
target_compile_definitions(spid-parser-check PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN _DISABLE_CONSTEXPR_MUTEX_CONSTRUCTOR)
