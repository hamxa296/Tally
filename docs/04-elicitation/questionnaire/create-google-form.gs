/**
 * Tally - Student Questionnaire (QST-01)
 * Creates the Google Form in your Drive.
 * How to use: script.google.com > New project > paste this file > save (Ctrl+S) > Run createTallyForm > approve permissions.
 * The form's edit and share links appear in the Execution log.
 * Styling (theme colour, header image, font) is set by hand: open the form > palette icon.
 */
function createTallyForm() {
  var form = FormApp.create("Tally 💸 Where does your money actually go?");
  form.setDescription("Takes less than a minute ⏱️ (honestly, quicker than deciding what to order at the café).\n\nWe're building Tally, an app that shows students exactly how much money they can spend, across all their banks and wallets. Your answers decide what we build.\n\n🔒 Anonymous. No account numbers or balances, ever.\nBy submitting, you're okay with us using your answers for our GIKI course project.");
  form.setCollectEmail(false);
  form.setProgressBar(true);
  form.setConfirmationMessage("That's it, you're done! 🎉 Thanks for helping us build Tally. Share this with a friend who's always \"broke by the 20th\" 😅");
  form.setShowLinkToRespondAgain(false);
  form.setAllowResponseEdits(false);
  form.addSectionHeaderItem().setTitle("Part 1 of 2 · Your money right now").setHelpText("Quick taps, no wrong answers.");
  form.addCheckboxItem().setTitle("Which of these do you use?").setChoiceValues(["Meezan Bank","NayaPay","SadaPay","JazzCash","Easypaisa","HBL","UBL","Another bank","Cash"]).showOtherOption(true).setHelpText("Pick all that apply").setRequired(true);
  form.addMultipleChoiceItem().setTitle("Do your banks or wallets send you EMAIL alerts for transactions?").setChoiceValues(["Yes, all of them","Yes, some of them","No, only SMS / app notifications","No idea"]).setHelpText("Not SMS, email").setRequired(true);
  form.addMultipleChoiceItem().setTitle("Where do you usually check your money?").setChoiceValues(["Phone 📱","Laptop 💻","Both"]).setRequired(true);
  form.addCheckboxItem().setTitle("How do you keep track of what you spend?").setChoiceValues(["Honestly, I don't","In my head","Notes app","Excel / Google Sheets","A budgeting app","I just check my bank app"]).showOtherOption(true).setHelpText("Pick all that apply").setRequired(true);
  form.addScaleItem().setTitle("Right now, how sure are you about how much you can freely spend?").setBounds(1, 5).setLabels("No clue 🤷", "To the rupee").setRequired(true);
  form.addCheckboxItem().setTitle("What do you keep money aside for?").setChoiceValues(["Mess / food","University fees","Transport","Savings","Family","Phone / subscriptions","Nothing, it's all one pile"]).showOtherOption(true).setHelpText("Pick all that apply").setRequired(true);
  form.addMultipleChoiceItem().setTitle("Ever spent money that was meant for something else?").setChoiceValues(["Never","Rarely","Sometimes","All the time"]).setHelpText("Like dipping into mess money for a night out 👀").setRequired(true);
  form.addGridItem().setTitle("Sound familiar?").setRows(["I can't easily see my total money across all accounts","I forget small purchases","Moving money between my own accounts confuses me","Writing down every transaction is too much effort"]).setColumns(["Nope","Kind of","Yes, that's me"]).setRequired(true);
  form.addPageBreakItem().setTitle("Part 2 of 2 · What you'd actually use").setHelpText("Almost done 🏁");
  form.addCheckboxItem().setTitle("Pick your top 3 features").setChoiceValues(["Auto-adds transactions from bank alert emails","Separate \"pots\" (mess, savings, fun...)","Locked savings / bills pots","Spending limit warnings","\"Can I afford this?\" check","AI guesses what each payment was for","Tracks money friends owe me","Spots recurring bills","Weekly / monthly summaries"]).setValidation(FormApp.createCheckboxValidation().setHelpText('Pick up to 3 please').requireSelectAtMost(3).build()).setHelpText("Choose up to 3").setRequired(true);
  form.addScaleItem().setTitle("Would you forward ONLY your bank alert emails to an app?").setBounds(1, 5).setLabels("No way", "Sure").setHelpText("Just the alerts. The app never sees the rest of your inbox.").setRequired(true);
  form.addScaleItem().setTitle("Would you let AI read transaction details (amount, payee, date) to sort them for you?").setBounds(1, 5).setLabels("No way", "Sure").setRequired(true);
  form.addMultipleChoiceItem().setTitle("When the app guesses what a payment was for, it should:").setChoiceValues(["Ask me every time","Only ask when it's unsure","Just do it, I'll fix mistakes"]).setRequired(true);
  form.addParagraphTextItem().setTitle("What's the most annoying thing about managing your money?").setHelpText("Optional, but we read every one").setRequired(false);
  form.addTextItem().setTitle("Want early access to Tally? Drop your email").setHelpText("Optional. Only used to invite you to try it.").setRequired(false);
  Logger.log('Edit link: ' + form.getEditUrl());
  Logger.log('Share link: ' + form.getPublishedUrl());
}
