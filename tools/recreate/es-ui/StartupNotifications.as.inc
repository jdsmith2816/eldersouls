   function BeginESUIStartup(loading)
   {
      var startup = this.ESUI.startup;
      if(startup == undefined || !startup.active || loading)
      {
         var pending = startup == undefined ? [] : startup.pending;
         var now = getTimer();
         this.ESUI.startup = {active:true,loading:loading,start:now,last:now,pending:pending,loggerReady:false,held:0};
         this.MessagesInstance.ESUIStartupActive = true;
         if(this.MessagesInstance.ESUIStartupText == undefined)
         {
            var layout = this.MessagesInstance.ESUILayout;
            this.MessagesInstance.createTextField("ESUIStartupText",this.MessagesInstance.getNextHighestDepth(),-2,(layout.maxLines - 1) * layout.lineHeight - 2,layout.width + 4,layout.lineHeight + 4);
         }
         var field = this.MessagesInstance.ESUIStartupText;
         var format = new TextFormat("$EverywhereFont",this.MessagesInstance.ESUILayout.fontSize,16777215);
         format.align = "left";
         field.setNewTextFormat(format);
         field.multiline = false;
         field.wordWrap = false;
         field.textAutoSize = "shrink";
         field.text = "Elder Souls initialization in progress... please wait";
         field.setTextFormat(format);
         field._visible = true;
      }
   }
   function SetESUIStartupLoaded()
   {
      var startup = this.ESUI.startup;
      if(startup.loading)
      {
         startup.loading = false;
         startup.start = startup.last = getTimer();
      }
   }
   function SetESUILoggerReady()
   {
      var startup = this.ESUI.startup;
      startup.loggerReady = true;
      var i = 0;
      while(i < startup.pending.length)
      {
         skse.SendModEvent("ESUI_HeldNotification",startup.pending[i].text,startup.pending[i].at - startup.start);
         i = i + 1;
      }
      startup.pending = [];
   }
   function HoldESUIMessage(message)
   {
      this.UpdateESUIStartup();
      var startup = this.ESUI.startup;
      if(!startup.active || message.substr(0,14) == "Elder Souls - ")
      {
         return false;
      }
      startup.last = getTimer();
      startup.held = startup.held + 1;
      if(startup.loggerReady)
      {
         skse.SendModEvent("ESUI_HeldNotification",message,startup.last - startup.start);
      }
      else
      {
         startup.pending.push({text:message,at:startup.last});
      }
      return true;
   }
   function UpdateESUIStartup()
   {
      var startup = this.ESUI.startup;
      var now = getTimer();
      if(startup.active && !startup.loading && (now - startup.last >= 3000 || now - startup.start >= 60000))
      {
         startup.active = false;
         this.MessagesInstance.ESUIStartupActive = false;
         this.MessagesInstance.ESUIStartupText._visible = false;
         this.MessagesInstance.MessageArray.push("Elder Souls initialization complete");
      }
   }
   function GetESUIStartupMetrics()
   {
      var startup = this.ESUI.startup;
      return {active:startup.active,loading:startup.loading,held:startup.held,pending:startup.pending.length,loggerReady:startup.loggerReady,elapsed:getTimer() - startup.start,quiet:getTimer() - startup.last,status:this.MessagesInstance.ESUIStartupText.text,statusVisible:this.MessagesInstance.ESUIStartupText._visible};
   }
