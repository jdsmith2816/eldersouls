es_add_plugin(water-material-fix
	NAME "ElderSoulsWaterMaterialFix"
	OUTPUT "ElderSoulsWaterMaterialFix"
	VERSION 1.0.0
	SOURCES src/main.cpp)

add_executable(water-material-fix-test EXCLUDE_FROM_ALL tests/ownership_test.cpp)
target_include_directories(water-material-fix-test PRIVATE src "${PROJECT_SOURCE_DIR}/common/include")
target_compile_options(water-material-fix-test PRIVATE /W4 /permissive- /utf-8 /EHsc)
target_compile_definitions(water-material-fix-test PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN _DISABLE_CONSTEXPR_MUTEX_CONSTRUCTOR)
