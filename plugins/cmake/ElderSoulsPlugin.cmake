function(es_add_plugin TARGET)
	cmake_parse_arguments(PARSE_ARGV 1 ES "" "NAME;PLUGIN_NAME;OUTPUT;VERSION;AUTHOR" "SOURCES")
	if(NOT ES_AUTHOR)
		set(ES_AUTHOR "jdsmith2816")
	endif()
	if(NOT ES_PLUGIN_NAME)
		set(ES_PLUGIN_NAME "${ES_NAME}")
	endif()

	add_commonlibsse_plugin(${TARGET}
		NAME "${ES_PLUGIN_NAME}"
		AUTHOR "${ES_AUTHOR}"
		VERSION ${ES_VERSION}
		USE_ADDRESS_LIBRARY
		SOURCES ${ES_SOURCES})

	set_target_properties(${TARGET} PROPERTIES OUTPUT_NAME "${ES_OUTPUT}")
	target_include_directories(${TARGET} PRIVATE
		"${PROJECT_SOURCE_DIR}/common/include"
		"${CMAKE_CURRENT_SOURCE_DIR}/src"
		"${SIMPLEINI_INCLUDE_DIRS}")
	target_precompile_headers(${TARGET} PRIVATE "${PROJECT_SOURCE_DIR}/common/include/PCH.h")
	target_compile_options(${TARGET} PRIVATE /W4 /permissive- /Zc:preprocessor /utf-8 /EHsc)
	# The game process may load an msvcp140.dll older than the build's headers; the constexpr
	# mutex constructor crashes against those.
	target_compile_definitions(${TARGET} PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN _DISABLE_CONSTEXPR_MUTEX_CONSTRUCTOR)

	install(FILES "$<TARGET_FILE:${TARGET}>" "$<TARGET_PDB_FILE:${TARGET}>"
		DESTINATION "${ES_NAME}/SKSE/Plugins" OPTIONAL)
endfunction()
