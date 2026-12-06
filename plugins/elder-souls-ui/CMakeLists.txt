es_add_plugin(elder-souls-ui
	NAME "ElderSoulsUI"
	OUTPUT "ElderSoulsUI"
	VERSION 1.0.0
	SOURCES src/main.cpp src/MenuDiorama.cpp)

install(FILES ElderSoulsUI.ini DESTINATION ElderSoulsUI/SKSE/Plugins)

add_executable(elder-souls-ui-readiness-test EXCLUDE_FROM_ALL tests/readiness.cpp)
target_include_directories(elder-souls-ui-readiness-test PRIVATE src)
