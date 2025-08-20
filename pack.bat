@echo off
setlocal

@REM :: 检查参数数量
@REM if "%~3"=="" (
@REM     echo 使用方法: nuitka_pack.bat [版本号] [生产版本] [保存地址]
@REM     exit /b 1
@REM )

@REM :: 设置参数
@REM set VERSION=%~1
@REM set PRODUCTION=%~2
@REM set OUTPUT_DIR=%~3
set /p VERSION=File Version:

set /p PRODUCTION=Product Version:

set /p OUTPUT_DIR=Output Dir:


:: 打印参数
echo VERSION: %VERSION%
echo PRODUCTION: %PRODUCTION%
echo OUTPUT_DIR: %OUTPUT_DIR%



:: 创建输出目录
if not exist "%OUTPUT_DIR%" mkdir "%OUTPUT_DIR%"

:: 打包命令（示例，根据实际需求调整）
echo pack the version %VERSION%...

:: 激活Conda虚拟环境
call conda activate py312

:: 检查Conda环境是否激活成功
if errorlevel 1 (
    echo Conda env activate failed,check the env name please。
    exit /b 1
)

nuitka --standalone --mingw64 --onefile --enable-plugin=tk-inter  --show-progress --disable-console --output-dir="%OUTPUT_DIR%"  --file-version="%VERSION%" --product-version="%PRODUCTION%" --file-description="log_search_tool" log_search.py

pause
:: 打包完成后打印信息
echo 打包完成，文件已保存到 %OUTPUT_DIR%

endlocal